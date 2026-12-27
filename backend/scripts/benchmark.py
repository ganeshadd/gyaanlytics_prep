"""GPU benchmark from section 11 of the BRD: 1, 5, 10, 15 and 20 replies at the same time.

    python scripts/benchmark.py --url http://10.0.0.2:11434 --model qwen3.5:9b

Set OLLAMA_NUM_PARALLEL on the GPU server to the level you want to test, then restart Ollama.
Choose the highest level that meets your targets, and use it for both OLLAMA_NUM_PARALLEL and MAX_CONCURRENT_GENERATIONS."""
import argparse
import asyncio
import json
import statistics
import subprocess
import time

import httpx

PROMPTS = ["Explain a left join with two small tables.", "Write a Python function that removes duplicates but keeps order, and explain it.",
           "What is an embedding? Use an everyday example from India.", "Write a DAX measure for year-on-year growth and explain each part.",
           "Give me three interview questions on SQL window functions, with model answers."]


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p))] if values else float("nan")


async def one(client, args, i):
    start, first, tokens, rate = time.perf_counter(), None, 0, 0.0
    body = {"model": args.model, "stream": True, "think": False, "messages": [{"role": "system", "content": "You are a patient tutor. " * 60}, {"role": "user", "content": PROMPTS[i % len(PROMPTS)]}],
            "options": {"num_predict": args.tokens, "num_ctx": args.context, "temperature": 0.4}}
    try:
        async with client.stream("POST", f"{args.url}/api/chat", json=body) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    return {"status": "failed"}
                if first is None and d.get("message", {}).get("content"):
                    first = time.perf_counter() - start
                if d.get("done"):
                    tokens = d.get("eval_count", 0)
                    rate = tokens / (d["eval_duration"] / 1e9) if d.get("eval_duration") else 0
        return {"status": "ok", "first": first or 0, "total": time.perf_counter() - start, "tokens": tokens, "rate": rate}
    except httpx.TimeoutException:
        return {"status": "timeout"}
    except httpx.HTTPError:
        return {"status": "failed"}


def gpu():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, check=True).stdout
        return [int(x) for x in out.splitlines()[0].split(",")]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


async def level(args, n):
    readings, running = [], True

    async def sample():
        while running:
            if g := await asyncio.to_thread(gpu):
                readings.append(g)
            await asyncio.sleep(1)
    sampler = asyncio.create_task(sample())
    start = time.perf_counter()
    async with httpx.AsyncClient(timeout=httpx.Timeout(args.timeout, connect=5), limits=httpx.Limits(max_connections=n)) as client:
        gate = asyncio.Semaphore(n)

        async def job(i):
            async with gate:
                return await one(client, args, i)
        results = await asyncio.gather(*[job(i) for i in range(max(n * args.rounds, 3))])
    wall = time.perf_counter() - start
    running = False
    await sampler
    ok = [r for r in results if r["status"] == "ok"]
    share = lambda s: 100 * sum(r["status"] == s for r in results) / len(results)  # noqa: E731
    return {"at once": n, "replies": len(results), "first word p50 s": pct([r["first"] for r in ok], .5), "first word p95 s": pct([r["first"] for r in ok], .95),
            "reply mean s": statistics.mean([r["total"] for r in ok]) if ok else float("nan"), "reply p95 s": pct([r["total"] for r in ok], .95),
            "tokens/s each": statistics.mean([r["rate"] for r in ok]) if ok else 0, "tokens/s total": sum(r["tokens"] for r in ok) / wall, "failed %": share("failed"), "timeout %": share("timeout"),
            "GPU % max": max((g[0] for g in readings), default=None), "VRAM MB max": max((g[1] for g in readings), default=None)}


async def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:11434")
    p.add_argument("--model", default="qwen3.5:9b")
    p.add_argument("--levels", default="1,5,10,15,20")
    p.add_argument("--rounds", type=int, default=3, help="replies per level = level x rounds")
    p.add_argument("--tokens", type=int, default=400)
    p.add_argument("--context", type=int, default=6000)
    p.add_argument("--timeout", type=float, default=180)
    p.add_argument("--json", help="also save the results to this file")
    args = p.parse_args()
    print("Warming up", flush=True)
    async with httpx.AsyncClient(timeout=args.timeout) as c:
        if (await one(c, args, 0))["status"] != "ok":
            raise SystemExit(f"{args.model} didn't answer at {args.url}. Is Ollama running, and is the model pulled?")
    rows = []
    for n in map(int, args.levels.split(",")):
        rows.append(await level(args, n))
        if len(rows) == 1:
            print("  ".join(f"{k:>16}" for k in rows[0]))
        print("  ".join(f"{('-' if v is None else f'{v:.2f}' if isinstance(v, float) else v):>16}" for v in rows[-1].values()), flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"model": args.model, "results": rows}, f, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
