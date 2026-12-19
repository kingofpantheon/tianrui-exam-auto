#!/usr/bin/env python3
"""本地 OCR + 内置题库匹配工具。

用法：
  python3 ocr_match.py match <map.json> [outdir] [--threshold 0.60] [--margin 0.12]
  python3 ocr_match.py lookup single#107 multi#99
  python3 ocr_match.py <image1> [image2 ...]

map.json 格式：{"1": "/path/q1.jpg", "2": "/path/q2.jpg", ...}
match 输出：
  answers.json  本地完整结果，可直接供回填脚本使用
  review.json   仅低置信度/未命中题，含 OCR 文本，发给模型复核
  batch.txt     极简题号->题库ID清单（命中题无需再发题干）
"""
import os, re, json, subprocess, difflib, sys, argparse, concurrent.futures
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, '题库.json')
SUPPLEMENT = os.path.join(HERE, '复核补充.json')
CORRECTION_LOG = os.path.join(HERE, '题库改错记录.json')
bank = json.load(open(BANK, encoding='utf-8'))

def norm(s):
    return re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', s or '')

def bigrams(s):
    return set(s[i:i+2] for i in range(len(s)-1))

def clean_body(txt):
    lines = []
    for l in (txt or '').splitlines():
        ll = l.strip()
        if not ll:
            continue
        if any(x in ll for x in ['法律知识考试', '答题卡', '立即交卷', '倒计时', '温馨提示']):
            continue
        if len(re.findall(r'[\u4e00-\u9fff]', ll)) < 2:
            continue
        lines.append(ll)
    return ''.join(lines)

def load_supplement():
    if not os.path.exists(SUPPLEMENT):
        return []
    try:
        return json.load(open(SUPPLEMENT, encoding='utf-8')).get('items', [])
    except Exception:
        return []

supp_items = load_supplement()

def remember_supplement(entries):
    """把模型复核确认过的题写入本地补充题库，未来直接高分命中。"""
    global supp_items
    items = load_supplement()
    seen = {(it.get('bank_id'), it.get('ocr_norm') or norm(clean_body(it.get('ocr_text', ''))))
            for it in items}
    added = 0
    for e in entries or []:
        bank_id = e.get('bank_id')
        if not bank_id:
            continue
        ocr_text = e.get('ocr_text', '')
        n = norm(clean_body(ocr_text))
        if not n:
            continue
        key = (bank_id, n)
        if key in seen:
            continue
        items.append({
            'bank_id': bank_id,
            'answer': e.get('answer') or '',
            'type': e.get('type') or '',
            'ocr_text': ocr_text,
            'ocr_norm': n,
            'source': e.get('source') or 'model_review',
        })
        seen.add(key)
        added += 1
    json.dump({'version': 1,
               'description': '模型复核确认过的题目 OCR 样本，用于下次直接本地命中',
               'items': items},
              open(SUPPLEMENT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    supp_items = items
    return added

def update_bank_answer(bank_id, new_answer, ocr_text='', source='wrong_review'):
    """用错题回顾页确认的正确答案更新主题库、补充库与改错记录。"""
    global supp_items
    if '#' not in (bank_id or ''):
        return False, None
    sec, num_s = bank_id.split('#', 1)
    try:
        num = int(num_s)
    except ValueError:
        return False, None
    q = bank_by_id.get(bank_id)
    if not q:
        return False, None
    old = q.get('answer')
    new_answer = (new_answer or '').strip()
    if not new_answer or new_answer == old:
        return False, old
    q['answer'] = new_answer
    # 更新内存与题库文件
    for qq in bank.get(sec, []):
        if qq.get('n') == num:
            qq['answer'] = new_answer
    json.dump(bank, open(BANK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for i, item in enumerate(bank_items):
        if item[0] == sec and item[1] == num:
            bank_items[i] = (item[0], item[1], new_answer, item[3], item[4], item[5], item[6])
            bank_tuple_by_id[bank_id] = bank_items[i]
            break
    # 补充题库里同一题也同步成新答案
    supp = load_supplement()
    changed = False
    for it in supp:
        if it.get('bank_id') == bank_id and it.get('answer') != new_answer:
            it['answer'] = new_answer
            changed = True
    if changed:
        json.dump({'version': 1,
                   'description': '模型复核确认过的题目 OCR 样本，用于下次直接本地命中',
                   'items': supp},
                  open(SUPPLEMENT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        supp_items = supp
    # 记录改错
    logs = []
    if os.path.exists(CORRECTION_LOG):
        try:
            logs = json.load(open(CORRECTION_LOG, encoding='utf-8'))
            if isinstance(logs, dict):
                logs = logs.get('items', [])
        except Exception:
            logs = []
    logs.append({
        'time': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
        'bank_id': bank_id,
        'old_answer': old,
        'new_answer': new_answer,
        'source': source,
        'ocr_text': ocr_text,
    })
    json.dump(logs, open(CORRECTION_LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return True, old

bank_items = []
bank_by_id = {}
bank_tuple_by_id = {}
for sec in ('single', 'multi', 'judge'):
    for q in bank[sec]:
        full = q['stem'] + ''.join(q['options'].get(k, '') for k in 'ABCD')
        n = norm(full)
        item = (sec, q['n'], q['answer'], n, bigrams(n), q['stem'], q['options'])
        bank_items.append(item)
        bank_by_id[f'{sec}#{q["n"]}'] = q
        bank_tuple_by_id[f'{sec}#{q["n"]}'] = item

def ocr(path):
    im = Image.open(path).convert('L')
    im = ImageOps.autocontrast(im)
    im = im.resize((im.width * 2, im.height * 2))
    tmp = '/tmp/ocr_' + re.sub(r'\W', '_', os.path.basename(path)) + '.png'
    im.save(tmp)
    try:
        out = subprocess.check_output(
            ['tesseract', tmp, 'stdout', '-l', 'chi_sim+eng', '--psm', '6'],
            stderr=subprocess.DEVNULL
        ).decode('utf-8', 'ignore')
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return out

def option_centers(path, nopts):
    """从截图左侧选项圆圈区域检测 A/B/C/D 的纵向中心坐标。"""
    im = Image.open(path).convert('L')
    px = im.load()
    groups, cur = [], []
    for y in range(330, min(1150, im.height)):
        c = sum(1 for x in range(35, 82) if px[x, y] < 120)
        if c >= 2:
            cur.append((y, c))
        elif cur:
            if len(cur) >= 3:
                groups.append(cur)
            cur = []
    if cur and len(cur) >= 3:
        groups.append(cur)
    centers = []
    for g in groups:
        centers.append(sum(y * c for y, c in g) // max(1, sum(c for y, c in g)))
    # 同一个选项的圆圈/换行可能形成相距约 30px 的双峰，先合并
    merged = []
    for y in centers:
        if merged and y - merged[-1] < 45:
            merged[-1] = (merged[-1] + y) // 2
        else:
            merged.append(y)
    return merged[-nopts:] if len(merged) >= nopts else merged

def match_text(txt):
    body = clean_body(txt)
    n = norm(body)
    bg = bigrams(n)
    scores = []
    for sec, num, ans, bn, bbg, stem, options in bank_items:
        if not bbg or not bg:
            continue
        inter = len(bg & bbg)
        j = inter / len(bg | bbg)
        r = difflib.SequenceMatcher(None, n[:1500], bn[:1500]).ratio()
        score = 0.7 * j + 0.3 * r
        scores.append((score, sec, num, ans, j, r, stem, options, body))
    # 复核补充题库：相同或高度相似的已确认 OCR 样本直接高分命中
    for sp in supp_items:
        sn = sp.get('ocr_norm') or norm(clean_body(sp.get('ocr_text', '')))
        if not sn or not bg:
            continue
        sbg = bigrams(sn)
        inter = len(bg & sbg)
        sj = inter / max(1, len(bg | sbg))
        sr = difflib.SequenceMatcher(None, n[:1500], sn[:1500]).ratio()
        sim = 0.7 * sj + 0.3 * sr
        if sj >= 0.62 or sr >= 0.78 or sim >= 0.72:
            item = bank_tuple_by_id.get(sp.get('bank_id'))
            if item:
                sec, num, ans, bn, bbg, stem, options = item
                confirmed_answer = sp.get('answer') or ans
                scores.append((0.95, sec, num, confirmed_answer, sj, sr, stem, options, body))
    # 同一题库条目可能同时有普通分数和复核样本分数，只保留最高分
    best = {}
    for item in scores:
        key = (item[1], item[2])
        if key not in best or item[0] > best[key][0]:
            best[key] = item
    scores = sorted(best.values(), reverse=True, key=lambda x: x[0])
    top = scores[0] if scores else None
    second = scores[1] if len(scores) > 1 else None
    return top, second, body

def process_one(item, args):
    exam_no, path = item
    txt = ocr(path)
    top, second, body = match_text(txt)
    if not top:
        return {
            'exam_no': int(exam_no), 'status': 'review', 'reason': 'no_match',
            'bank_id': None, 'answer': None, 'score': 0.0, 'margin': 0.0,
            'option_y': [], 'ocr': txt, 'path': path
        }
    score, sec, num, ans, j, r, stem, options, _ = top
    second_score = second[0] if second else 0.0
    margin = score - second_score
    auto = (score >= args.threshold and margin >= args.margin)
    nopts = len(options) if options else 2
    return {
        'exam_no': int(exam_no),
        'status': 'auto' if auto else 'review',
        'reason': '' if auto else ('low_score' if score < args.threshold else 'small_margin'),
        'bank_id': f'{sec}#{num}',
        'answer': ans,
        'score': round(score, 3),
        'margin': round(margin, 3),
        'jaccard': round(j, 3),
        'ratio': round(r, 3),
        'option_y': option_centers(path, nopts),
        'ocr': txt,
        'path': path,
    }

def cmd_match(args):
    mapping = json.load(open(args.map, encoding='utf-8'))
    if isinstance(mapping, list):
        mapping = {str(i + 1): p for i, p in enumerate(mapping)}
    outdir = args.outdir or os.path.join(os.path.dirname(os.path.abspath(args.map)), 'exam_out')
    os.makedirs(outdir, exist_ok=True)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for res in ex.map(lambda kv: process_one(kv, args), mapping.items()):
            results.append(res)
    results.sort(key=lambda x: x['exam_no'])
    answer_map = {str(r['exam_no']): r['answer'] for r in results if r['status'] == 'auto'}
    option_y_map = {str(r['exam_no']): r['option_y'] for r in results}
    review = [r for r in results if r['status'] != 'auto']
    full = {'question_count': len(results), 'auto_count': len(answer_map),
            'review_count': len(review), 'results': results}
    json.dump(full, open(os.path.join(outdir, 'answers.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    json.dump({'answer_map': answer_map, 'option_y_map': option_y_map,
               'need_review': [r['exam_no'] for r in review]},
              open(os.path.join(outdir, 'fill_plan.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    review_payload = []
    for r in review:
        review_payload.append({
            'exam_no': r['exam_no'],
            'candidate_bank_id': r['bank_id'],
            'candidate_answer': r['answer'],
            'score': r['score'],
            'margin': r['margin'],
            'ocr_text': r['ocr'],
        })
    json.dump(review_payload, open(os.path.join(outdir, 'review.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, 'batch.txt'), 'w', encoding='utf-8') as f:
        for r in results:
            if r['status'] == 'auto':
                f.write(f"{r['exam_no']:02d} -> {r['bank_id']} {r['answer']} auto\n")
            else:
                f.write(f"{r['exam_no']:02d} -> {r['bank_id']} REVIEW score={r['score']} margin={r['margin']}\n")
    print(f"auto={len(answer_map)} review={len(review)}")
    print('review_questions:', [r['exam_no'] for r in review])
    print('outputs:', outdir)

def cmd_lookup(args):
    for bid in args.ids:
        q = bank_by_id.get(bid)
        if not q:
            print(bid, 'NOT_FOUND')
            continue
        print(json.dumps({'id': bid, 'answer': q['answer'], 'type': q['type'],
                          'stem': q['stem'], 'options': q['options']}, ensure_ascii=False))

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    m = sub.add_parser('match')
    m.add_argument('map')
    m.add_argument('outdir', nargs='?')
    m.add_argument('--threshold', type=float, default=0.60)
    m.add_argument('--margin', type=float, default=0.12)
    m.set_defaults(func=cmd_match)
    l = sub.add_parser('lookup')
    l.add_argument('ids', nargs='+')
    l.set_defaults(func=cmd_lookup)
    args = ap.parse_args()
    if args.cmd:
        args.func(args)
        return
    # 兼容旧用法：直接传图片
    for p in sys.argv[1:]:
        top, second, _ = match_text(ocr(p))
        if top:
            print('FILE', os.path.basename(p), 'MATCH', top[1], top[2], top[3],
                  'score', round(top[0], 3), 'stem', top[6][:50])

if __name__ == '__main__':
    main()
