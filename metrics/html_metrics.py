import re
from difflib import SequenceMatcher

from bs4 import BeautifulSoup
from nltk.translate.bleu_score import sentence_bleu


def extract_1_height_subtrees(html):
    """Extract 1-height subtrees from HTML string."""
    subtrees = set()
    soup = BeautifulSoup(html, 'html.parser')

    for element in soup.find_all():
        subtree = (element.name,) + tuple(child.name for child in element.children if child.name)
        if len(subtree) > 1:
            subtrees.add(subtree)

    return subtrees


def html_tree_bleu(reference_html, hypothesis_html):
    ref_subtrees = extract_1_height_subtrees(reference_html)
    hyp_subtrees = extract_1_height_subtrees(hypothesis_html)

    matching_subtrees = len(ref_subtrees.intersection(hyp_subtrees))
    total_subtrees = len(ref_subtrees)

    return matching_subtrees / total_subtrees if total_subtrees > 0 else 0.0


def HTML_bleu(reference_html_path, generated_html_path):
    with open(reference_html_path, "r", encoding="utf-8") as f:
        reference_html = f.read()
    with open(generated_html_path, "r", encoding="utf-8") as f:
        generated_html = f.read()

    reference_tokens = reference_html.split()
    generated_tokens = generated_html.split()

    if not reference_tokens or not generated_tokens:
        return 0.0

    return sentence_bleu([reference_tokens], generated_tokens)


def _normalize_html(html: str) -> str:
    html = re.sub(r'\s+', ' ', html)
    html = re.sub(r'>\s+<', '><', html)
    return html.strip().lower()


def _extract_tags(html: str) -> list:
    return re.findall(r'<[^>]+>', html)


def _tokenize_html(html: str) -> list:
    return re.findall(r'<[^>]+>|[\w]+|[^\s\w]', html)


def code_similarity(reference_html: str, generated_html: str) -> dict:
    """
    Compute code similarity metrics between two HTML strings.

    Returns a dict with:
      - fuzz_ratio (0-100, primary metric, rapidfuzz or SequenceMatcher fallback)
      - sequence_similarity (0-100)
      - token_similarity (0-100)
      - structure_similarity (0-100)
      - jaccard_similarity (0-100)
    """
    try:
        from rapidfuzz import fuzz
        fuzz_ratio = fuzz.ratio(reference_html, generated_html)
    except ImportError:
        fuzz_ratio = SequenceMatcher(None, reference_html, generated_html).ratio() * 100

    ref_norm = _normalize_html(reference_html)
    gen_norm = _normalize_html(generated_html)

    sequence_similarity = SequenceMatcher(None, ref_norm, gen_norm).ratio() * 100

    ref_tokens = _tokenize_html(ref_norm)
    gen_tokens = _tokenize_html(gen_norm)
    token_similarity = SequenceMatcher(None, ref_tokens, gen_tokens).ratio() * 100

    ref_tags = _extract_tags(ref_norm)
    gen_tags = _extract_tags(gen_norm)
    structure_similarity = SequenceMatcher(None, ref_tags, gen_tags).ratio() * 100

    ref_set = set(ref_tokens)
    gen_set = set(gen_tokens)
    union = ref_set | gen_set
    jaccard_similarity = len(ref_set & gen_set) / len(union) * 100 if union else 0.0

    return {
        "fuzz_ratio": fuzz_ratio,
        "sequence_similarity": sequence_similarity,
        "token_similarity": token_similarity,
        "structure_similarity": structure_similarity,
        "jaccard_similarity": jaccard_similarity,
    }
