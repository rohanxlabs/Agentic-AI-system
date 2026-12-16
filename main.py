"""Main entry point for the Agentic AI System."""

import logging
import sys
import asyncio
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from agents.manager import AgentManager
from config.config import LOG_LEVEL, LOG_FILE
from llm.groq_client import GroqLLMClient

# Setup logging
log_path = Path(LOG_FILE)
log_path.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler(log_path), logging.StreamHandler()],
)
logger = logging.getLogger(__name__)
console = Console()


def main() -> None:
    """Run the Agentic AI System."""
    try:
        # Initialize components
        logger.info("Initializing Agentic AI System...")

        manager = AgentManager(GroqLLMClient())

        # Get user goal
        console.print("\n[bold cyan]Agentic AI System[/bold cyan]", justify="center")
        console.print("-" * 50, justify="center")

        goal = console.input("\n[bold]Enter your autonomous goal:[/bold] ")

        if not goal.strip():
            console.print("[red]Error: Goal cannot be empty[/red]")
            return

        console.print(Panel(goal, title="Goal", expand=False))

        # Run the system
        logger.info(f"Starting system with goal: {goal}")
        console.print("\n[bold cyan]Running agent system...[/bold cyan]\n")

        result = asyncio.run(manager.run(goal))

        # Display results
        console.print(Panel("[bold green]FINAL OUTPUT[/bold green]", expand=False))
        console.print(result.answer or "The agent did not produce an answer.")

        logger.info("System completed successfully")
        console.print("\n[bold green]✓ System completed successfully[/bold green]")

    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        console.print(f"[red]Configuration Error: {e}[/red]")
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("System interrupted by user")
        console.print("\n[yellow]System interrupted[/yellow]")
        sys.exit(0)
    except Exception as e:
        logger.exception("Unexpected error occurred")
        console.print(f"[red]Error: {e}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
