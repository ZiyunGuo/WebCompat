import base64
import json
import logging
import os
import re
import retry
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

logger = logging.getLogger(__name__)

_openai_client = None

# ---------------------------------------------------------------------------
# Likert single-evaluation prompt (verbatim from WebDevJudge/prompts/likert_prompt.py)
# ---------------------------------------------------------------------------
LIKERT_PROMPT_SINGLE = """You are an expert Quality Assurance engineer specializing in web development. Your objective is to meticulously evaluate a web development task. You will be provided with the user's initial query and the solution ({input_type}). Based on these inputs, you will assess the quality of the solution across several key dimensions. For each sub-criteria, you must provide a rating on a 5-point Likert scale, where 1 represents "Very Poor" and 5 represents "Excellent". Be as objective as possible.

## Evaluation Criteria
1. Functional Correctness and Completeness
    - 1.1 **Core Functionality**: Evaluates if the primary features and requirements specified in the user query are implemented correctly and function as expected.
    - 1.2 **Content Accuracy and Completeness**: Assesses if all the required content (text, images, links, etc.) is present, accurate, and correctly placed as per the user's query.
    - 1.3 **Boundary Conditions and Corner Cases**: Examines the solution's behavior with unexpected or extreme user inputs.
    - 1.4 **Error Handling**: Evaluates the system's ability to handle errors gracefully. This includes providing clear, user-friendly error messages and preventing application crashes due to invalid operations.

2. User Interface Quality
    - 2.1 **Visual Consistency and Cohesion**: Assesses the consistency of design elements such as color schemes, typography, spacing, and component styling throughout the webpage.
    - 2.2 **Layout, Structure, and Responsiveness**: Evaluates the overall layout and structural organization of the content. This also critically assesses the responsiveness of the design across different screen sizes (desktop, tablet, mobile).
    - 2.3 **Aesthetic Appeal**: Assesses the overall visual appeal of the webpage. This includes the effective use of color, typography, imagery, and whitespace to create an engaging and modern user interface.

3. Code Quality
    - 3.1 **Readability and Maintainability**: Assesses the clarity and organization of the code. This includes proper indentation, meaningful variable names, comments where necessary, and a logical file structure.
    - 3.2 **Modularity and Reusability**: Evaluates whether the code is broken down into logical, reusable components or functions, avoiding monolithic structures and code duplication.
    - 3.3 **Scalability and Efficiency**: Assesses the efficiency of the code, as well as the ability to scale the codebase for future enhancements or new features.

4. Interactivity:
    - 4.1 **Effectiveness**: Assesses the functionality and user experience of interactive elements like buttons, forms, menus, and sliders. This includes visual feedback on user actions (e.g., hover states, loading indicators).
    - 4.2 **Logical Correctness**: Evaluates whether the application state changes correctly in response to user interactions.
    - 4.3 **Accessibility**: Evaluates how easy and intuitive it is for a user to navigate the webpage and interact with its elements to achieve their goals.

## User Query
{user_query}

## Code
```tsx
{code}
```
"""

LIKERT_OUTPUT_SINGLE = """\n\n## Output Format
Begin your evaluation by providing a short explanation. End your output with a json object wrapped with ```json at the beginning and ``` at the end. Use the sub-criterion id as the key and assign a score from 1 to 5 as the value. Do not include any other text after the json object.

Here is an example of the output format:
```json
{
    "1.1": 5,
    "1.2": 4,
    "1.3": 3,
    "1.4": 2,
    "2.1": 5,
    "2.2": 4,
    "2.3": 3,
    "3.1": 5,
    "3.2": 4,
    "3.3": 3,
    "4.1": 5,
    "4.2": 4,
    "4.3": 3
}
```
"""

CODE_ONLY_INPUT_SINGLE = "code of the webpage"
INPUT_SINGLE = "code of the web, and a screenshot of the initial state of the webpage"

# All 13 sub-criteria keys expected in the Likert judge output
LIKERT_CRITERIA_KEYS = [
    "1.1", "1.2", "1.3", "1.4",
    "2.1", "2.2", "2.3",
    "3.1", "3.2", "3.3",
    "4.1", "4.2", "4.3",
]

# Default user query for design-to-code reproduction tasks
_DEFAULT_USER_QUERY = (
    "Reproduce the webpage shown in the reference screenshot as accurately as possible. "
    "Ensure all visual elements, layout, content, and styling are faithfully reproduced."
)


def _get_openai_client():
    global _openai_client
    if _openai_client is None:
        _openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    return _openai_client


def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def _construct_single_message(user_query, code, image_path=None):
    """Build the Likert single-evaluation message list (mirrors likert.py construct_prompt_single)."""
    if image_path is not None:
        content = []
        content.append({
            "type": "text",
            "text": LIKERT_PROMPT_SINGLE.format(
                input_type=INPUT_SINGLE, user_query=user_query, code=code
            ),
        })
        content.append({"type": "text", "text": "\n\n## Initial State\n"})
        content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/png;base64,{encode_image(image_path)}",
                "detail": "high",
            },
        })
        content.append({"type": "text", "text": LIKERT_OUTPUT_SINGLE})
        return [{"role": "user", "content": content}]
    else:
        text_content = (
            LIKERT_PROMPT_SINGLE.format(
                input_type=CODE_ONLY_INPUT_SINGLE, user_query=user_query, code=code
            )
            + LIKERT_OUTPUT_SINGLE
        )
        return [{"role": "user", "content": text_content}]


def _extract_json(text):
    """Strip markdown code fences and return parsed JSON."""
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        text = match.group(1)
    return json.loads(text.strip())


def _call_with_temperature(client, model_name, messages, temperature):
    """
    Call the OpenAI chat completions API.

    Reasoning models (o-series, gpt-5.x) reject any temperature other than the
    default. If the API returns a 400 'unsupported_value' error for the
    temperature parameter, the call is retried once without it.
    """
    kwargs = dict(
        model=model_name,
        messages=messages,
        max_completion_tokens=4096,
        temperature=temperature,
        seed=42,
    )
    try:
        return client.chat.completions.create(**kwargs)
    except Exception as exc:
        msg = str(exc)
        if "temperature" in msg and ("unsupported" in msg or "does not support" in msg):
            logger.warning(
                "Model %r does not support temperature; retrying without it.", model_name
            )
            kwargs.pop("temperature")
            kwargs.pop("seed", None)
            return client.chat.completions.create(**kwargs)
        raise


@retry.retry(tries=3, delay=2)
def gpt_as_judge(model_name, user_query, code, image_path=None, temperature=0.0):
    """Call the LLM judge with the Likert single-evaluation prompt."""
    messages = _construct_single_message(user_query, code, image_path)
    response = _call_with_temperature(_get_openai_client(), model_name, messages, temperature)
    return response.choices[0].message.content.strip()


def compute_mlmm_metrics(
    generated_html_path,
    original_image_path,
    model_name="gpt-4.1",
    user_query=None,
    with_image=True,
):
    """
    Evaluate a generated HTML file using the Likert single-prompt judge.

    Args:
        generated_html_path: Path to the generated HTML file.
        original_image_path: Path to the reference screenshot (used as initial state image).
        model_name: OpenAI model to use as judge.
        user_query: Task description shown to the judge. Defaults to design-to-code prompt.
        with_image: If True, include the reference screenshot in the prompt.

    Returns:
        dict mapping Likert sub-criterion IDs (e.g. "1.1") to integer scores (1-5).

    Raises:
        FileNotFoundError: If generated_html_path does not exist.
        ValueError: If the judge response cannot be parsed after all retries.
    """
    if user_query is None:
        user_query = _DEFAULT_USER_QUERY

    if not os.path.exists(generated_html_path):
        raise FileNotFoundError(f"Generated HTML not found: {generated_html_path}")

    with open(generated_html_path, "r", encoding="utf-8") as f:
        code = f.read()

    image_path = None
    if with_image:
        if not os.path.exists(original_image_path):
            logger.warning(
                "Reference image not found: %s; falling back to code-only evaluation.",
                original_image_path,
            )
        else:
            image_path = original_image_path

    max_retries = 5
    raw = None
    last_exc = None
    for attempt in range(max_retries):
        temperature = 0.0 + 0.1 * attempt
        try:
            raw = gpt_as_judge(model_name, user_query, code, image_path, temperature=temperature)
            result = _extract_json(raw)
            missing = [k for k in LIKERT_CRITERIA_KEYS if k not in result]
            if missing:
                raise ValueError(f"Missing Likert criterion keys in response: {missing}")
            return result
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                logger.warning(
                    "Attempt %d/%d failed: %s. Retrying with temperature=%.1f...",
                    attempt + 1, max_retries, exc, temperature + 0.1,
                )
            else:
                logger.error(
                    "All %d attempts failed for %s. Last response: %s",
                    max_retries, generated_html_path, raw,
                )

    raise ValueError(
        f"Failed to obtain valid Likert scores after {max_retries} attempts: {last_exc}"
    )


_UI_QUALITY_KEYS = ["2.1", "2.2", "2.3"]


def compute_overall_llm(mlmm_result):
    """
    Compute overall score from UI Quality sub-criteria (2.1, 2.2, 2.3).

    Returns avg(2.1, 2.2, 2.3) / 5, range 0.2–1.0.
    """
    scores = [mlmm_result[k] for k in _UI_QUALITY_KEYS if k in mlmm_result]
    if not scores:
        raise ValueError("No UI quality scores (2.1-2.3) found in mlmm_result.")
    return sum(scores) / len(scores) / 5
