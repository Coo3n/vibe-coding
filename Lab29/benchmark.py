"""Fixed, public reasoning benchmark; answers never enter the model prompt."""
import json


QUESTIONS = [
    {"id": "arithmetic", "question": "Compute 6 * 7.", "answer": 42},
    {"id": "inventory", "question": "A shop has 30 books, sells 18 and receives 5. How many books remain?", "answer": 17},
    {"id": "percentage", "question": "What is 25 percent of 60?", "answer": 15},
    {"id": "equation", "question": "Solve for x: 3*x + 5 = 29.", "answer": 8},
    {"id": "perimeter", "question": "A rectangle has sides 7 and 5. What is its perimeter?", "answer": 24},
    {"id": "sequence", "question": "What is the next integer: 1, 1, 2, 3, 5, 8, 13, ...?", "answer": 21},
    {"id": "median", "question": "Find the median of these numbers: 2, 17, 9, 4, 12.", "answer": 9},
    {"id": "logic", "question": "A box has 4 red and 5 blue balls. Without looking, what is the minimum number to draw to guarantee at least one blue ball? No replacement.", "answer": 5},
    {"id": "time", "question": "A train leaves at 09:35 and arrives at 09:49 on the same day. How many minutes did it travel?", "answer": 14},
    {"id": "remainder", "question": "What is the remainder when 38 is divided by 7?", "answer": 3},
]
# A draw of five balls must include blue because only four red exist.
TEMPLATES = {
    "concise": 'Return only a JSON object with one integer field "answer".\nQuestion: {question}',
    "deliberate": 'Solve the problem carefully. Check your arithmetic and logical assumptions silently. Do not output reasoning. Return only a JSON object with one integer field "answer".\nProblem: {question}',
    "fewshot": 'Return only JSON with integer field "answer".\nExample: What is 2 + 3? -> {{"answer":5}}\nExample: What is 10 - 6? -> {{"answer":4}}\nQuestion: {question}',
}


def _variant(name, model="qwen2.5:3b", context=2048, template="concise",
             quantization="Q4_K_M", parameters="3.1B"):
    return dict(name=name, model=model, context=context, template=template,
                quantization=quantization, parameters=parameters)


VARIANTS = [
    _variant("baseline-q4"),
    _variant("same-size-q8", model="qwen2.5:3b-instruct-q8_0", quantization="Q8_0"),
    _variant("smaller-q4", model="qwen2.5:1.5b", parameters="1.5B"),
    _variant("context-512", context=512),
    _variant("context-8192", context=8192),
    _variant("prompt-deliberate", template="deliberate"),
    _variant("prompt-fewshot", template="fewshot"),
]


def make_prompt(question, template):
    if template not in TEMPLATES:
        raise ValueError(f"Unknown template: {template}")
    return TEMPLATES[template].format(question=question)


def grade(text, expected):
    text = text.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[8:-4]
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return False
    return (isinstance(value, dict) and set(value) == {"answer"}
            and type(value["answer"]) is int and value["answer"] == expected)


def validate_metadata(variant, metadata):
    details = metadata.get("details", {})
    expected = {"family": "qwen2", "parameter_size": variant["parameters"],
                "quantization_level": variant["quantization"]}
    mismatches = [f"{key}: expected {value}, got {details.get(key)!r}"
                  for key, value in expected.items() if details.get(key) != value]
    return "; ".join(mismatches) or None
