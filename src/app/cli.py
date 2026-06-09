from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.graph import ShoppingAssistant


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Student scaffold CLI.")
    parser.add_argument("--question", help="Run one question through the graph.")
    parser.add_argument("--test-file", default="data/test.json")
    parser.add_argument("--trace-file", default=None)
    parser.add_argument("--batch", action="store_true")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    assistant = ShoppingAssistant()

    if args.batch:
        test_file_path = Path(args.test_file)
        if not test_file_path.exists():
            print(f"Error: Test file not found at {test_file_path}")
            return
            
        output_dir = Path("artifacts/traces")
        print(f"Running batch test from {test_file_path}...")
        result = assistant.run_batch(test_file=test_file_path, output_dir=output_dir, rebuild_index=True)
        print(f"Batch completed. Total questions processed: {result['total']}")
        print(f"Summary and traces saved to {output_dir}")
    elif args.question:
        trace_file_path = Path(args.trace_file) if args.trace_file else None
        print(f"Question: {args.question}")
        result = assistant.ask(args.question, trace_file=trace_file_path)
        print("\n=== FINAL ANSWER ===")
        print(result["final_answer"])
        if trace_file_path:
            print(f"\nTrace saved to {trace_file_path}")
    else:
        print("Please provide either --question or --batch.")


if __name__ == "__main__":
    main()
