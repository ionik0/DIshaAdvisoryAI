"""The chat language rule (ANSWERS 110): English and Hinglish pass, other languages are refused.
Uses spaCy's word lists only (no language model is loaded). SAMPLE questions, made up."""

import pytest

from app.adapters.presidio.language import looks_like_another_language


@pytest.mark.parametrize("text", [
    "Should I open a second chai stall near the college or wait until the first makes a profit?",
    "Is a cloud kitchen viable in Pune with 3 lakh rupees of capital?",
    "Should I sell at Café Coffee Day prices or lower ones for students in Jaipur?",
    "Can I use Swiggy and Zomato both, or is one enough for a new cloud kitchen in Indore?",
    "Mera chai ka business kaise badhaun, kya mujhe naya stall kholna chahiye?",
    "Kya 2 lakh mein cafe khul sakta hai?",
    "GST registration for SaaS?",  # too short to judge
    "Mon café",  # too short to judge
    "Our margin is 38% and rent is ₹45,000 a month. Can we break even by March?",
    "",
])
def test_english_and_hinglish_pass(text):
    assert looks_like_another_language(text) is False


@pytest.mark.parametrize("text", [
    "Comment puis-je augmenter les ventes de mon café avec un petit budget?",
    "¿Cómo puedo aumentar las ventas de mi cafetería con poco dinero?",
    "Wie kann ich mit wenig Geld den Umsatz meines Cafés steigern?",
    "Come posso aumentare le vendite del mio bar con un piccolo budget?",
    "Bagaimana cara meningkatkan penjualan kafe saya dengan modal kecil?",
    "मेरा चाय का बिजनेस कैसे बढ़ाऊं?",  # Hindi in Devanagari is refused too, like the KB
    "क्या मुझे नया स्टॉल खोलना चाहिए या नहीं, मेरे पास दो लाख रुपये हैं",
    "Как увеличить продажи моего кафе?",
])
def test_other_languages_are_caught(text):
    assert looks_like_another_language(text) is True


def test_one_paragraph_in_another_language_is_enough():
    text = ("Should I open a second chai stall near the college?\n\n"
            "Comment puis-je augmenter les ventes de mon café avec un petit budget?")
    assert looks_like_another_language(text) is True


def test_a_hindi_shop_name_inside_an_english_question_passes():
    text = "My shop is called चायवाला and sells tea near the college. Should I open a second one?"
    assert looks_like_another_language(text) is False
