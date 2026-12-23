"""Run by the TradingAgents environment, which holds the ChatGPT sign-in and the price source.

Reads one JSON request on standard input and writes one JSON reply on standard output.
"""

import contextlib
import json
import sys
from datetime import date, timedelta


def ask(request: dict) -> dict:
    from tradingagents.llm_clients.factory import create_llm_client

    llm = create_llm_client(provider="chatgpt", model=request["model"]).get_llm()
    shaped = llm.with_structured_output(request["schema"], method="json_schema", strict=True,
                                        include_raw=True)
    reply = shaped.invoke([("system", request["system"]), ("human", request["prompt"])])
    if reply["parsed"] is None:
        raise RuntimeError(f"The model gave no usable reply: {reply['parsing_error']}")
    return {"reply": reply["parsed"], "usage": reply["raw"].usage_metadata}


def closes(request: dict) -> dict:
    """Daily closes of the ``days`` up to the analysis date, oldest first, in prices of that day."""
    import yfinance

    day = date.fromisoformat(request["as_of"])
    ticker = yfinance.Ticker(request["ticker"])
    found = ticker.history(start=day - timedelta(days=request["days"]), end=day + timedelta(days=1),
                           auto_adjust=False)["Close"].dropna()
    # Yahoo restates old prices for later splits; undo that to get the prices of the day.
    parts = 1.0
    for when, ratio in ticker.splits.items():
        if when.date() > day:
            parts *= ratio
    return {"closes": [[str(when.date()), round(float(value) * parts, 4)]
                       for when, value in found.items()]}


def history(request: dict) -> dict:
    """Every daily close since ``start`` in the prices of each day, and the share splits."""
    import yfinance

    ticker = yfinance.Ticker(request["ticker"])
    found = ticker.history(start=request["start"], auto_adjust=False)["Close"].dropna()
    splits = [(str(when.date()), float(ratio)) for when, ratio in ticker.splits.items()]
    rows = []
    for when, value in found.items():
        day = str(when.date())
        parts = 1.0
        for split_day, ratio in splits:
            if split_day > day:
                parts *= ratio
        rows.append([day, round(float(value) * parts, 4)])
    return {"closes": rows, "splits": splits}


def tradingagents(request: dict) -> dict:
    """Run TradingAgents as it is, and write down what each of its tools returned."""
    import functools
    import threading
    from pathlib import Path

    from langchain_core.callbacks import BaseCallbackHandler
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    folder = Path(request["folder"])
    folder.mkdir(parents=True, exist_ok=True)

    class Recorder(BaseCallbackHandler):
        raise_error = True  # without the record the report's numbers could not be checked

        def __init__(self) -> None:
            self.started, self.lock, self.used = {}, threading.Lock(), {}

        def on_llm_end(self, response, *, run_id, **_):
            message = getattr(response.generations[0][0], "message", None)
            # By id, as the same call may be told twice: by the model and by the graph.
            self.used[run_id] = getattr(message, "usage_metadata", None) or {}

        def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **_):
            given = input_str if inputs is None else inputs
            self.started[run_id] = (serialized or {}).get("name", ""), given

        def on_tool_end(self, output, *, run_id, **_):
            name, given = self.started.pop(run_id)
            line = json.dumps({"tool": name, "input": given,
                               "output": str(getattr(output, "content", output))},
                              ensure_ascii=False, default=str)
            # Appended, so that a run resumed after a stop keeps what it had already read.
            with self.lock, (folder / "tools.jsonl").open("a", encoding="utf-8") as file:
                file.write(line + "\n")

    config = DEFAULT_CONFIG | {
        "llm_provider": request["provider"], "deep_think_llm": request["deep"],
        "quick_think_llm": request["quick"], "output_language": "English",
        "results_dir": str(folder), "data_cache_dir": str(folder / "cache"),
        # Its own memory of past runs would make a report depend on the order of the runs.
        "memory_log_path": str(folder / "memory.md"), "checkpoint_enabled": True}
    recorder = Recorder()
    graph = TradingAgentsGraph(selected_analysts=("market", "fundamentals"), config=config,
                               callbacks=[recorder])
    graph.propagator.get_graph_args = functools.partial(graph.propagator.get_graph_args,
                                                        callbacks=[recorder])
    state, rating = graph.propagate(request["ticker"], request["as_of"])
    graph.save_reports(state, request["ticker"], folder / "reports")
    used = [dict(one) for one in recorder.used.values()]
    return {"rating": rating, "settings": graph.run_settings(),
            "usage": {"calls": len(used), "input_tokens": sum(u.get("input_tokens", 0) for u in used),
                      "output_tokens": sum(u.get("output_tokens", 0) for u in used)},
            **{key: state[key] for key in ("final_trade_decision", "fundamentals_report",
                                           "market_report")}}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    work = {"ask": ask, "closes": closes, "history": history,
            "tradingagents": tradingagents}[request["do"]]
    with contextlib.redirect_stdout(sys.stderr):  # only the reply may reach standard output
        reply = work(request)
    json.dump(reply, sys.stdout)
