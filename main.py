"""
main.py - terminal version of AI Study Concierge.

Same flow as the Streamlit app (app.py), which is the main front end:
source -> difficulty -> 5 question diagnostic -> study pack -> final quiz.
"""

import os
import sys

from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown

import tools

console = Console()


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def ask_choice(prompt, valid):
    """Keep asking until the answer is one of `valid`."""
    while True:
        answer = console.input(prompt).strip().lower()
        if answer in valid:
            return answer
        console.print("[red]Please enter one of: " + ", ".join(valid) + "[/red]")


def run_quiz(questions, title):
    """Ask a set of questions and return (score, weak concepts, strong concepts)."""
    console.print(Panel("[bold]" + title + "[/bold]"))
    score = 0
    weak, strong = [], []

    for index, question in enumerate(questions, 1):
        console.print("\n[bold]Q" + str(index) + ": " + question["question"] + "[/bold]")
        for number, option in enumerate(question["options"], 1):
            console.print("  " + str(number) + ". " + option)

        valid = [str(n) for n in range(1, len(question["options"]) + 1)]
        picked = ask_choice("\nYour answer (1-" + str(len(question["options"])) + "): ", valid)
        given = question["options"][int(picked) - 1]

        concept = question.get("concept") or question["question"]
        if tools.answer_matches(given, question["correct_answer"]):
            console.print("[bold green]Correct.[/bold green]")
            score += 1
            strong.append(concept)
        else:
            console.print("[bold red]Not quite.[/bold red] The answer was: "
                          + question["correct_answer"])
            weak.append(concept)

        console.print("[italic cyan]" + question["explanation"] + "[/italic cyan]")

    return score, weak, strong


def choose_source():
    """Option 3 is the PDF reader, which was written but never wired up before."""
    console.print("\n[bold yellow]Where should the material come from?[/bold yellow]")
    console.print("1. Search a topic on Wikipedia")
    console.print("2. Ask a question")
    console.print("3. Read one of your PDFs")

    choice = ask_choice("\n> ", ["1", "2", "3"])

    if choice == "1":
        topic = console.input("Topic: ").strip()
        return tools.fetch_wikipedia_content(topic), topic

    if choice == "2":
        question = console.input("Question: ").strip()
        return tools.fetch_gemini_content(question), question

    path = console.input("Path to the PDF: ").strip().strip('"').strip("'")
    return tools.read_pdf_content(path), os.path.basename(path)


def main():
    clear_screen()
    console.print(Panel.fit("[bold cyan]AI STUDY CONCIERGE[/bold cyan]"))

    # Use GEMINI_API_KEY from .env if it is there; otherwise just ask for it.
    if not tools.has_api_key():
        console.print("[yellow]No GEMINI_API_KEY found in your .env file.[/yellow]")
        console.print("[dim]Get a free key from https://aistudio.google.com/app/apikey[/dim]")
        tools.set_api_key(console.input("Paste your Gemini API key: ").strip())

    try:
        tools.ensure_api_key()
    except tools.StudyFlowError as exc:
        console.print("[bold red]" + str(exc) + "[/bold red]")
        sys.exit(1)

    try:
        content, label = choose_source()
    except tools.StudyFlowError as exc:
        console.print("[bold red]" + str(exc) + "[/bold red]")
        sys.exit(1)

    console.print("\n[bold yellow]How well do you know this already?[/bold yellow]")
    chosen = ask_choice("beginner / intermediate / advanced: ", tools.LEVELS)

    try:
        with console.status("[green]Writing five questions to see what you know..."):
            diagnostic = tools.generate_diagnostic_quiz(content)
    except tools.StudyFlowError as exc:
        console.print("[bold red]" + str(exc) + "[/bold red]")
        sys.exit(1)

    clear_screen()
    score, weak, strong = run_quiz(diagnostic, "Quick check: " + label)
    total = len(diagnostic)
    level = tools.resolve_level(chosen, score, total)

    console.print("\n[bold yellow]Diagnostic: " + str(score) + "/" + str(total)
                  + " - teaching at " + level + "[/bold yellow]")

    try:
        with console.status("[green]Building a pack pitched at " + level + "..."):
            pack = tools.generate_study_pack(content, level, weak, strong)
    except tools.StudyFlowError as exc:
        console.print("[bold red]" + str(exc) + "[/bold red]")
        sys.exit(1)

    saved = tools.save_results({
        "source": label, "chosen_level": chosen,
        "diagnostic_score": score, "resolved_level": level, "pack": pack,
    })
    if saved:
        console.print("[dim]Saved to " + saved + "[/dim]")

    best = None
    while True:
        clear_screen()
        console.print(Panel("[bold blue]" + pack["topic_title"]
                            + "  (" + level + ")[/bold blue]"))
        if pack["level_note"]:
            console.print("[italic]" + pack["level_note"] + "[/italic]\n")

        console.print("1. [bold]Read the summary[/bold]")
        console.print("2. [bold]Flashcards[/bold]")
        console.print("3. [bold]Final quiz[/bold]"
                      + ("" if best is None else "   [dim]best " + str(best)
                         + "/" + str(len(pack["quiz"])) + "[/dim]"))
        console.print("4. [bold red]Exit[/bold red]")

        action = ask_choice("\nChoose (1-4): ", ["1", "2", "3", "4"])

        if action == "1":
            clear_screen()
            console.print(Panel("[bold]SUMMARY[/bold]"))
            console.print(Markdown(pack["summary"]))
            console.input("\n[dim]Press Enter to go back...[/dim]")

        elif action == "2":
            if not pack["flashcards"]:
                console.print("[yellow]No flashcards came back for this topic.[/yellow]")
                console.input("\n[dim]Press Enter...[/dim]")
                continue
            for index, card in enumerate(pack["flashcards"], 1):
                clear_screen()
                console.print(Panel("Card " + str(index) + "/"
                                    + str(len(pack["flashcards"]))))
                console.print("\n[bold cyan]FRONT:[/bold cyan] " + card["front"])
                console.input("\n[dim][Press Enter to flip][/dim]")
                console.print("\n[bold green]BACK:[/bold green] " + card["back"])
                console.input("\n[dim][Press Enter for the next card][/dim]")

        elif action == "3":
            if not pack["quiz"]:
                console.print("[yellow]No quiz questions came back.[/yellow]")
                console.input("\n[dim]Press Enter...[/dim]")
                continue
            clear_screen()
            quiz_score, _, _ = run_quiz(pack["quiz"], "Final quiz")
            best = quiz_score if best is None else max(best, quiz_score)
            console.print("\n[bold yellow]Score: " + str(quiz_score) + "/"
                          + str(len(pack["quiz"])) + "   best: " + str(best)
                          + "/" + str(len(pack["quiz"])) + "[/bold yellow]")
            console.input("\n[dim]Press Enter to go back. Pick 3 again to reattempt.[/dim]")

        else:
            console.print("[bold green]Happy studying.[/bold green]")
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped.[/dim]")
