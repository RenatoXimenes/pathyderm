import re


def is_mojibake(text: str) -> bool:
    """
    Detects if the text contains a significant amount of CJK characters,
    which indicates Mojibake (encoding issues) in non-Asian documents.
    """
    if not text:
        return False

    # Regex for CJK Unified Ideographs
    cjk_pattern = re.compile(r"[\u4e00-\u9fff]")

    # Count CJK characters
    cjk_chars = cjk_pattern.findall(text)
    cjk_count = len(cjk_chars)
    total_len = len(text)

    if total_len == 0:
        return False

    ratio = cjk_count / total_len

    print(f"Text Length: {total_len}")
    print(f"CJK Count: {cjk_count}")
    print(f"Ratio: {ratio:.4f}")

    # Thresholds:
    # If we have more than 50 CJK chars and they make up > 5% of the text, it's likely Mojibake.
    # Or if we have a very high number of CJK chars (e.g. > 100) regardless of ratio (for long docs).

    if cjk_count > 20 and ratio > 0.05:
        return True

    return False


bad_text = """
## I - RELATÓRIO:

呲慴愭獥⁤攠懧⁯牤楮楡Ⱐ慪畩穡摡⁰敬 INSTITUTO HOSPITAL DE BASE DO DISTRITO FEDERAL (IHBDF) 敭⁦慣攠摡 UNIÃO Ⱐ潢橥瑩癡湤漠灲潶業敮瑯 橵物獤楣楯湡氠灡牡

- 愮 摥捬慲慲⁯⁤楲敩瑯⁤漠䅵瑯爠䥈䈬⁤敳摥⁡⁤慴愠摯⁰牯瑯捯汯⁤漠灥摩摯 慤浩湩獴牡瑩癯 ㈸⼰㈯㈰ㄸ⤬⁯甬⁣慳漠滣漠獥橡⁥獳攠漠敮瑥湤業敮瑯⁤ 噯獳愠䕸捥泪湣楡Ⱐ敭⁤慴愠煵攠汨攠桯當敲⁰潲⁢敭⁦楸慲Ⱐ潢瑥滧⁤ 䍥牴楦楣懧⁤攠䕮瑩摡摥⁂敮敦楣敮瑥⁤攠䅳獩獴捩愠卡賓攠⡃䕂䅓⤬ 摥瑥牭楮慮摯⵳攠啮槣漠⡍楮楳瓩物漠摡⁓懺摥⤠煵攠慤潴攠慳⁭敤楤慳 捡拭癥楳
"""

good_text = """
I – RELATÓRIO:
Trata-se de ação ordinária, ajuizada pelo INSTITUTO HOSPITAL DE
BASE DO DISTRITO FEDERAL (IHBDF) em face da UNIÃO, objetivando provimento
jurisdicional para:
"""

if __name__ == "__main__":
    print("--- Testing Bad Text ---")
    is_bad = is_mojibake(bad_text)
    print(f"Is Mojibake? {is_bad}")

    print("\n--- Testing Good Text ---")
    is_good_bad = is_mojibake(good_text)
    print(f"Is Mojibake? {is_good_bad}")
