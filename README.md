# howto.py

CLI assistant that answers "how do I ..." operating-system questions with:

- a short description
- one runnable terminal command tailored to the current OS
- automatic copy of that command to clipboard

The tool uses a local Ollama model by default: `gemma4:e2b`.

## Prerequisites

1. Install Ollama: [https://ollama.com/](https://ollama.com/)
2. Pull at least one model (default shown):

```bash
ollama pull gemma4:e2b
```

3. Ensure Ollama service is running on `http://localhost:11434`

## Usage

```bash
python howto.py "how do I get a list of all files in this folder and all subfolders?"
```

Verbose mode (prints generated prompt and raw LLM output):

```bash
python howto.py --verbose "how do I get a list of all files in this folder and all subfolders?"
```

Choose a specific model:

```bash
python howto.py --model gemma3:1b "how do I list files"
```

List available local models:

```bash
python howto.py --model
```

If you pass an unknown model name, the script falls back to the default model (`gemma4:e2b`).

## Output

The program prints:

- `Description: ...`
- `Command: ...`
- clipboard copy status

## Notes

- Commands are generated for the OS where the script runs.
- If Ollama is not reachable, the script exits with an error message.

