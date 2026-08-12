import numpy as np
import torch
from torch.nn.functional import cosine_similarity
import cv2
import clip
import easyocr
from nltk.translate.bleu_score import sentence_bleu
from skimage.metrics import structural_similarity as ssim
from PIL import Image

_ocr_reader = None
_clip_model = None
_clip_preprocess = None
_clip_device = None


def _get_ocr_reader():
    global _ocr_reader
    if _ocr_reader is None:
        _ocr_reader = easyocr.Reader(['en'], gpu=False)
    return _ocr_reader


def _get_clip_model():
    global _clip_model, _clip_preprocess, _clip_device
    if _clip_model is None:
        _clip_device = "cuda" if torch.cuda.is_available() else "cpu"
        _clip_model, _clip_preprocess = clip.load("ViT-B/32", device=_clip_device)
    return _clip_model, _clip_preprocess, _clip_device


def get_text_from_image(image_path):
    result = _get_ocr_reader().readtext(image_path)
    texts = ""
    for (bbox, text, confidence) in result:
        texts += (" " + text)
    return texts


def get_bleu(reference_image, generated_image):
    text1 = get_text_from_image(np.array(reference_image))
    text2 = get_text_from_image(np.array(generated_image))
    if text1 and text2:
        return sentence_bleu([text1], text2)
    elif not text1 and not text2:
        return 1
    return None


def clip_similarity(image_path1, image_path2):
    model, preprocess, device = _get_clip_model()
    if isinstance(image_path1, str) and isinstance(image_path2, str):
        img1 = Image.open(image_path1)
        img2 = Image.open(image_path2)
    else:
        img1 = image_path1
        img2 = image_path2
    img1 = preprocess(img1).unsqueeze(0).to(device)
    img2 = preprocess(img2).unsqueeze(0).to(device)

    with torch.no_grad():
        features1 = model.encode_image(img1)
        features2 = model.encode_image(img2)

    features1 = features1 / features1.norm(p=2, dim=-1, keepdim=True)
    features2 = features2 / features2.norm(p=2, dim=-1, keepdim=True)

    return cosine_similarity(features1, features2)


def ssim_similarity(image_path1, image_path2):
    image1 = cv2.imread(image_path1, cv2.IMREAD_GRAYSCALE)
    image2 = cv2.imread(image_path2, cv2.IMREAD_GRAYSCALE)
    image2_resized = cv2.resize(image2, (image1.shape[1], image1.shape[0]))
    score, diff = ssim(image1, image2_resized, full=True)
    return score
