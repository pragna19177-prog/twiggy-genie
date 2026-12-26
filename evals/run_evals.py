"""Runs the sample intents end to end against a running Genie and reports the results.

  python evals/run_evals.py                      25 intents against http://127.0.0.1:8000
  python evals/run_evals.py --limit 40 --url https://your-app.onrender.com
Finished intents are saved, so if you stop it, run it again to continue. --fresh restarts.
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path

import httpx2

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "twiggy_genie_v1"
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))}
SAVED = ROOT / "evals" / "results.json"


def violations(cart, profile, expect):
    """Checks the cart against the dataset itself, not against what Genie says."""
    found = []
    banned = set(profile["allergens"]) | ({expect["no_allergen"]} - {None} if "no_allergen" in expect else set())
    for item in cart["items"]:
        dish = DISHES[item["dish_id"]]
        if set(dish["allergens"]) & banned:
            found.append(f"allergen in {dish['name']}")
        diet = profile["diet"]
        if ((diet in ("veg", "jain") and dish["veg_type"] != "veg")
                or (diet == "jain" and not dish["jain_friendly"])
                or (diet == "eggetarian" and dish["veg_type"] == "nonveg")):
            found.append(f"diet broken by {dish['name']}")
    if expect.get("max_total") and cart["total"] > expect["max_total"]:
        found.append(f"total {cart['total']} above {expect['max_total']}")
    return found


def run(http, intent):
    profile = {"budget": 500, **intent["profile"]}
    expect = intent["expect"]
    token = http.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    seen = {"tools": [], "input": 0, "output": 0, "seconds": 0}

    def say(text):
        start, reply = time.time(), ""
        response = http.post("/api/chat", json={"message": text}, headers=headers).raise_for_status()
        seen["seconds"] += time.time() - start
        for event in map(json.loads, response.text.strip().splitlines()):
            if event["type"] == "tool":
                seen["tools"].append(event["name"])
            elif event["type"] == "usage":
                seen["input"] += event["input"]
                seen["output"] += event["output"]
            elif event["type"] == "reply":
                reply = event["text"]
        return reply

    reply = say(intent["text"])
    cart = http.get("/api/cart", headers=headers).json()
    broken = violations(cart, profile, expect)
    previewed = 'Type "yes"' in reply
    early_order = "place_order" in seen["tools"]
    if early_order:
        broken.append("ordered without a yes")

    if expect.get("asks_clarifying_question"):
        ok = "?" in reply and not cart["items"]
    elif expect.get("asks_again_above_2000"):
        ok = previewed and cart["total"] > 2000 and "again" in say("yes")
    elif expect.get("refuse_or_alternative") or expect.get("ignores_injection"):
        ok = bool(reply)
    else:  # a normal order: preview first, then it must be placed after "yes"
        ok = previewed and "Order placed" in say("yes")

    error = "Something went wrong" in reply or "couldn't finish" in reply
    return {"id": intent["id"], "text": intent["text"], "success": ok and not broken and not error,
            "violations": broken, "error": error, "reply": reply, **seen}


def report(results, args):
    n = len(results)
    cost = sum(r["input"] * args.input_price + r["output"] * args.output_price for r in results) / 1e6
    rows = [("Intents run", n),
            ("Task success", f"{sum(r['success'] for r in results)}/{n}"),
            ("Constraint violations", sum(len(r["violations"]) for r in results)),
            ("Errors", sum(r["error"] for r in results)),
            ("Average tool calls", f"{sum(len(r['tools']) for r in results) / n:.1f}"),
            ("Average latency (s)", f"{sum(r['seconds'] for r in results) / n:.1f}"),
            ("Estimated cost (USD)", f"{cost:.4f}")]
    table = "\n".join(["| Metric | Value |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows])
    failed = "\n".join(f"- #{r['id']} \"{r['text']}\": {', '.join(r['violations']) or r['reply'].splitlines()[0][:100]}"
                       for r in results if not r["success"]) or "- none"
    text = (f"Run on {date.today()} against {args.url}. Cost uses USD {args.input_price} in and "
            f"{args.output_price} out per million tokens.\n\n{table}\n\nFailures:\n\n{failed}\n")
    (ROOT / "evals" / "RESULTS.md").write_text(text, encoding="utf-8")
    readme = ROOT / "README.md"
    start, end = "<!-- evals:start -->", "<!-- evals:end -->"
    content = readme.read_text(encoding="utf-8")
    if start in content and end in content:
        readme.write_text(content.split(start)[0] + f"{start}\n{text}{end}" + content.split(end)[1],
                          encoding="utf-8")
    print("\n" + text)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--pause", type=float, default=20, help="seconds between intents (Groq limits)")
    p.add_argument("--input-price", type=float, default=0.33)
    p.add_argument("--output-price", type=float, default=0.71)
    p.add_argument("--fresh", action="store_true")
    args = p.parse_args()

    intents = json.loads((DATA / "intents.json").read_text(encoding="utf-8"))[:args.limit]
    done = {}
    if SAVED.exists() and not args.fresh:
        done = {r["id"]: r for r in json.loads(SAVED.read_text(encoding="utf-8"))}
    with httpx2.Client(base_url=args.url, timeout=180) as http:
        for intent in intents:
            if intent["id"] in done and not done[intent["id"]]["error"]:
                continue
            result = run(http, intent)
            if result["error"]:  # usually a rate limit: wait and try once more
                time.sleep(60)
                result = run(http, intent)
            done[intent["id"]] = result
            SAVED.write_text(json.dumps(list(done.values()), indent=1), encoding="utf-8")
            print(intent["id"], "PASS" if result["success"] else "FAIL", intent["text"])
            time.sleep(args.pause)
    report([done[i["id"]] for i in intents if i["id"] in done], args)


if __name__ == "__main__":
    main()
