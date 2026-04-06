"""Main ETL script — runs data ingestion pipelines.

Usage:
    python -m scripts.run_etl --all          # Full load (first time)
    python -m scripts.run_etl --daily        # Daily sync (cron)
    python -m scripts.run_etl --camara       # Camara only
    python -m scripts.run_etl --senado       # Senado only
    python -m scripts.run_etl --tse          # TSE only (default: 2022)
    python -m scripts.run_etl --cgu          # CGU only (requires token)
"""

import argparse
import logging
import sys
from datetime import date, timedelta

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("etl")


def run_camara_full():
    from src.etl.camara import sync_deputados, enrich_deputados, sync_votacoes, sync_proposicoes

    logger.info("=" * 60)
    logger.info("CAMARA DOS DEPUTADOS — Full Load")
    logger.info("=" * 60)

    deps = sync_deputados()
    logger.info(f"Deputies: {deps}")

    enriched = enrich_deputados()
    logger.info(f"Profiles enriched: {enriched}")

    votes = sync_votacoes(data_inicio=date(2025, 1, 1))
    logger.info(f"Votes: {votes}")

    for bill_type in ["PL", "PEC", "MP"]:
        for year in [2025, 2026]:
            props = sync_proposicoes(sigla_tipo=bill_type, ano=year)
            logger.info(f"Propositions {bill_type}/{year}: {props}")


def run_senado_full():
    from src.etl.senado import sync_senadores, sync_votacoes

    logger.info("=" * 60)
    logger.info("SENADO FEDERAL — Full Load")
    logger.info("=" * 60)

    senators = sync_senadores()
    logger.info(f"Senators: {senators}")

    sessions, votes = sync_votacoes(data_inicio=date(2025, 1, 1))
    logger.info(f"Sessions: {sessions}, Votes: {votes}")


def run_tse(year: int = 2022):
    from src.etl.tse import sync_tse

    logger.info("=" * 60)
    logger.info(f"TSE — Election Data {year}")
    logger.info("=" * 60)

    sync_tse(year)


def run_cgu(year: int | None = None):
    from src.etl.cgu import sync_cgu

    logger.info("=" * 60)
    logger.info(f"CGU — Portal da Transparencia {year or 'current'}")
    logger.info("=" * 60)

    contracts, expenditures = sync_cgu(year)
    logger.info(f"Contracts: {contracts}, Expenditures: {expenditures}")


def run_daily():
    from src.etl.camara import sync_deputados, sync_votacoes as camara_votes
    from src.etl.senado import sync_senadores, sync_votacoes as senado_votes

    yesterday = date.today() - timedelta(days=1)
    today = date.today()

    logger.info("=" * 60)
    logger.info(f"DAILY SYNC — {today}")
    logger.info("=" * 60)

    # Camara
    sync_deputados()
    camara_votes(data_inicio=yesterday, data_fim=today)

    # Senado
    sync_senadores()
    senado_votes(data_inicio=yesterday, data_fim=today)

    # Simplify new entries
    try:
        from src.nlp.simplifier import simplify_all
        logger.info("Simplifying new entries...")
        results = simplify_all()
        logger.info(f"Simplified: {results}")
    except Exception as e:
        logger.warning(f"Simplification skipped: {e}")

    logger.info("Daily sync complete.")


def main():
    parser = argparse.ArgumentParser(description="ETL Pipeline")
    parser.add_argument("--all", action="store_true", help="Full load (first time)")
    parser.add_argument("--daily", action="store_true", help="Daily sync")
    parser.add_argument("--camara", action="store_true", help="Camara only")
    parser.add_argument("--senado", action="store_true", help="Senado only")
    parser.add_argument("--tse", action="store_true", help="TSE only")
    parser.add_argument("--cgu", action="store_true", help="CGU only (requires CGU_API_TOKEN)")
    parser.add_argument("--ano", type=int, default=2022, help="Year for TSE/CGU (default: 2022)")
    args = parser.parse_args()

    if args.all:
        run_camara_full()
        run_senado_full()
        run_tse(args.ano)
        try:
            run_cgu()
        except RuntimeError as e:
            logger.warning(f"CGU skipped: {e}")
    elif args.daily:
        run_daily()
    elif args.camara:
        run_camara_full()
    elif args.senado:
        run_senado_full()
    elif args.tse:
        run_tse(args.ano)
    elif args.cgu:
        run_cgu(args.ano if args.ano != 2022 else None)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
