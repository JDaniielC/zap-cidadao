"""Batch simplification of legislative text using Gemini LLM.

Usage:
    python -m scripts.run_simplify --all            # All tables
    python -m scripts.run_simplify --camara         # Camara votacoes only
    python -m scripts.run_simplify --senado         # Senado votacoes only
    python -m scripts.run_simplify --proposicoes    # Camara proposicoes only
"""

import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("simplify")


def main():
    parser = argparse.ArgumentParser(description="Simplify legislative text with Gemini LLM")
    parser.add_argument("--all", action="store_true", help="Simplify all tables")
    parser.add_argument("--camara", action="store_true", help="Camara votacoes")
    parser.add_argument("--senado", action="store_true", help="Senado votacoes")
    parser.add_argument("--proposicoes", action="store_true", help="Camara proposicoes")
    args = parser.parse_args()

    if not any([args.all, args.camara, args.senado, args.proposicoes]):
        parser.print_help()
        sys.exit(1)

    from src.nlp.simplifier import (
        simplify_all,
        simplify_camara_proposicoes,
        simplify_camara_votacoes,
        simplify_senado_votacoes,
    )

    if args.all:
        results = simplify_all()
        logger.info(f"Done! Results: {results}")
        return

    if args.camara:
        total = simplify_camara_votacoes()
        logger.info(f"Camara votacoes: {total} simplified")

    if args.senado:
        total = simplify_senado_votacoes()
        logger.info(f"Senado votacoes: {total} simplified")

    if args.proposicoes:
        total = simplify_camara_proposicoes()
        logger.info(f"Camara proposicoes: {total} simplified")


if __name__ == "__main__":
    main()
