
import argparse
import json
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.request


OLLAMA_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL_NAME = "gemma4:e2b"
LIST_MODELS_SENTINEL = "__LIST_AVAILABLE_MODELS__"


def detect_environment() -> tuple[str, str]:
    """Return OS and shell hints for prompt tailoring."""
    os_name = platform.system().lower()
    if os_name == "windows":
        return "Windows", "PowerShell"
    if os_name == "darwin":
        return "macOS", "zsh"
    if os_name == "linux":
        return "Linux", "bash"
    return platform.system(), "default shell"


def build_prompt(question: str, os_label: str, shell_label: str) -> str:
    return (
        "You are an OS command assistant. "
        f"The user is on {os_label} and likely uses {shell_label}. "
        "Answer with one short description and one command tailored to that environment. "
        "Return ONLY JSON using this exact schema: "
        '{"description":"...","command":"..."}. '
        "Rules: keep command to a single line, no markdown, no backticks, no extra keys. "
        f"User question: {question}"
    )


def list_available_models() -> list[str]:
    """Return local Ollama model names from `ollama list`."""
    result = subprocess.run(
        ["ollama", "list"],
        capture_output=True,
        text=True,
        check=True,
    )

    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        return []

    models: list[str] = []
    for line in lines:
        if line.lower().startswith("name"):
            continue
        model_name = line.split()[0]
        if model_name:
            models.append(model_name)
    return models


def resolve_model_name(requested_model: str | None) -> tuple[str, list[str], bool]:
    """Resolve requested model to a valid model, falling back to default."""
    available_models = list_available_models()

    if requested_model and requested_model in available_models:
        return requested_model, available_models, True

    return DEFAULT_MODEL_NAME, available_models, False


def call_ollama(prompt: str, model_name: str) -> str:
    payload = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "system",
                "content": "You provide safe, practical OS terminal commands.",
            },
            {"role": "user", "content": prompt},
        ],
    }

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=360) as response:
            body = response.read().decode("utf-8")
    except urllib.error.URLError as exc:
        raise RuntimeError(
            "Could not connect to local Ollama at http://localhost:11434. "
            f"Start Ollama and make sure {DEFAULT_MODEL_NAME} is installed."
        ) from exc

    try:
        parsed = json.loads(body)
        return parsed["message"]["content"]
    except (KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError("Ollama returned an unexpected response format.") from exc


def extract_answer(raw_text: str) -> tuple[str, str]:
    """Parse model output JSON and return (description, command)."""
    cleaned = raw_text.strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError("Model output did not contain a JSON object.")

    candidate = cleaned[start : end + 1]
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        # Some models emit Windows paths like C:\Temp as C:\Temp without escaping.
        repaired = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", candidate)
        data = json.loads(repaired)

    description = str(data.get("description", "")).strip()
    command = str(data.get("command", "")).strip()

    if not description or not command:
        raise ValueError("Model output JSON is missing description or command.")

    return description, command


def copy_to_clipboard(command: str) -> tuple[bool, str]:
    os_name = platform.system().lower()
    try:
        if os_name == "windows":
            subprocess.run(
                ["clip"],
                input=command,
                text=True,
                check=True,
                shell=True,
            )
            return True, "Command copied to clipboard."

        if os_name == "darwin":
            subprocess.run(["pbcopy"], input=command, text=True, check=True)
            return True, "Command copied to clipboard."

        for tool in ("wl-copy", "xclip", "xsel"):
            if tool == "wl-copy":
                result = subprocess.run(
                    [tool], input=command, text=True, check=False
                )
                if result.returncode == 0:
                    return True, "Command copied to clipboard."
            if tool == "xclip":
                result = subprocess.run(
                    [tool, "-selection", "clipboard"],
                    input=command,
                    text=True,
                    check=False,
                )
                if result.returncode == 0:
                    return True, "Command copied to clipboard."
            if tool == "xsel":
                result = subprocess.run(
                    [tool, "--clipboard", "--input"],
                    input=command,
                    text=True,
                    check=False,
                )
                if result.returncode == 0:
                    return True, "Command copied to clipboard."
    except Exception as exc:
        return False, f"Could not copy command to clipboard: {exc}"

    return (
        False,
        "Could not copy command to clipboard. Install wl-copy, xclip, or xsel.",
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ask how to do OS tasks and get a runnable command."
    )
    parser.add_argument(
        "question",
        nargs="*",
        help="Question about how to do something in this operating system.",
    )
    parser.add_argument(
        "--model",
        nargs="?",
        const=LIST_MODELS_SENTINEL,
        default=None,
        help=(
            "Model name to use. If provided without a value, prints available "
            "models from `ollama list`."
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print the generated prompt and raw AI answer.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.model == LIST_MODELS_SENTINEL:
        try:
            model_names = list_available_models()
        except Exception as exc:
            print(f"Error getting model list: {exc}", file=sys.stderr)
            return 1

        if not model_names:
            print("No models found.")
            return 0

        print("Available models:")
        for model_name in model_names:
            print(model_name)
        return 0

    if not args.question:
        print("Error: question is required unless --model is used without a value.", file=sys.stderr)
        return 2

    question_text = " ".join(args.question).strip()

    os_label, shell_label = detect_environment()
    prompt = build_prompt(question_text, os_label, shell_label)

    selected_model = DEFAULT_MODEL_NAME
    model_was_valid = True
    try:
        selected_model, _, model_was_valid = resolve_model_name(args.model)
    except Exception as exc:
        if args.verbose:
            print(f"Model lookup failed, using default model: {exc}")
            print()

    if args.verbose:
        print("Prompt:")
        print(prompt)
        print()

    if args.verbose:
        print(f"AI model: {selected_model}")
        if args.model and not model_was_valid:
            print(
                f"Requested model '{args.model}' not found. Using default model {DEFAULT_MODEL_NAME}."
            )
        print(f"Registered OS: {os_label}")
        print(f"Registered terminal: {shell_label}")
        print()

    try:
        raw_answer = call_ollama(prompt, selected_model)
        description, command = extract_answer(raw_answer)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.verbose:
        print("Raw AI answer:")
        print(raw_answer)
        print()

    copied, copy_message = copy_to_clipboard(command)

    print(f"Description: {description}")
    print(f"Command: {command}")
    print(copy_message)

    return 0 if copied else 0


if __name__ == "__main__":
    raise SystemExit(main())
