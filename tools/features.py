"""OpenType features for Clawd Mono (feaLib source, filtered to existing glyphs)."""

PUNCT_OPEN = [
    'uniFF08',  # （
    'uni3014',  # 〔
    'uniFF3B',  # ［
    'uniFF5B',  # ｛
    'uni3010',  # 【
    'uni3016',  # 〖
    'uni3008',  # 〈
    'uni300A',  # 《
    'uni300C',  # 「
    'uni300E',  # 『
]

PUNCT_CLOSE = [
    'uniFF09',  # ）
    'uni3015',  # 〕
    'uniFF3D',  # ］
    'uniFF5D',  # ｝
    'uni3011',  # 】
    'uni3017',  # 〗
    'uni3009',  # 〉
    'uni300B',  # 》
    'uni300D',  # 」
    'uni300F',  # 』
    'uni3001',  # 、
    'uni3002',  # 。
    'uniFF0C',  # ，
    'uniFF0E',  # ．
    'uniFF1A',  # ：
    'uniFF1B',  # ；
    'uniFF1F',  # ？
    'uniFF01',  # ！
]

PUNCT_MID = [
    'uni30FB',  # ・
]


def fea(glyphs):
    out = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;', 'languagesystem hani dflt;']

    def have(*names):
        return all(n in glyphs for n in names)

    if have('zero', 'zero.dot'):
        out.append('feature zero {\n  sub zero by zero.dot;\n} zero;')

    ss = {
        'ss01': [('a', 'a.single')],
        'ss03': [('i', 'i.spark'), ('j', 'j.spark')],
        'ss04': [('g', 'g.double')],
    }
    for tag, pairs in ss.items():
        rules = [f'  sub {a} by {b};' for a, b in pairs if have(a, b)]
        if rules:
            out.append(f'feature {tag} {{\n' + '\n'.join(rules) + f'\n}} {tag};')

    p_open = [g for g in PUNCT_OPEN if g in glyphs]
    p_close = [g for g in PUNCT_CLOSE if g in glyphs]
    p_mid = [g for g in PUNCT_MID if g in glyphs]
    p_space = ['uni3000'] if 'uni3000' in glyphs else []

    if p_open or p_close or p_mid:
        if p_open:
            out.append(f'@punct_open = [{" ".join(p_open)}];')
        if p_close:
            out.append(f'@punct_close = [{" ".join(p_close)}];')
        if p_mid:
            out.append(f'@punct_mid = [{" ".join(p_mid)}];')

        # Unconditional half-width forms (1100 -> 550, staying on the 550-unit monospace grid).
        halt_rules = []
        if p_open:
            halt_rules.append('  pos @punct_open <-550 0 -550 0>;')
        if p_close:
            halt_rules.append('  pos @punct_close <0 0 -550 0>;')
        if p_mid:
            halt_rules.append('  pos @punct_mid <-275 0 -550 0>;')
        out.append('feature halt {\n' + '\n'.join(halt_rules) + '\n} halt;')

        # Contextual half-width spacing (CLREQ / W3C chws): squeeze adjacent full-width
        # punctuation pairs into exact 550-unit cells without breaking code alignment.
        if p_close:
            out.append('lookup chws_trim_right {\n  pos @punct_close <0 0 -550 0>;\n} chws_trim_right;')
        if p_open:
            out.append('lookup chws_trim_left {\n  pos @punct_open <-550 0 -550 0>;\n} chws_trim_left;')

        chws_rules = []
        if p_close:
            after = []
            if p_close:
                after.append('@punct_close')
            if p_open:
                after.append('@punct_open')
            if p_mid:
                after.append('@punct_mid')
            after.extend(p_space)
            chws_rules.append(f"  pos @punct_close' lookup chws_trim_right [{' '.join(after)}];")
        if p_open:
            before = ['@punct_open']
            if p_mid:
                before.append('@punct_mid')
            before.extend(p_space)
            chws_rules.append(f"  pos [{' '.join(before)}] @punct_open' lookup chws_trim_left;")
        if chws_rules:
            out.append('feature chws {\n' + '\n'.join(chws_rules) + '\n} chws;')

    return '\n'.join(out) + '\n'
