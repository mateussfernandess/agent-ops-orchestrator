"""Permite `python -m aop ...`, equivalente ao script `aop` (útil quando o venv não está ativado)."""

from .cli import main

raise SystemExit(main())
