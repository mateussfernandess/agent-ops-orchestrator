"""Gera tickets sintéticos em data/tickets.jsonl.

Uso: python scripts/generate_tickets.py [--n 7] [--seed 42] [--out data/tickets.jsonl]
"""

import argparse

from aop.synthetic import write_tickets

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=7)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/tickets.jsonl")
    a = ap.parse_args()
    print(f"{len(write_tickets(a.out, a.n, a.seed))} tickets sintéticos gravados em {a.out}")
