"""Yu-Gi-Oh! OCG card database tools."""


def main() -> None:
    """Console script entry point."""
    import sys

    from ocg_card_db.cli import main as cli_main

    sys.exit(cli_main())
