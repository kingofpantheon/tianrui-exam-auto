#!/usr/bin/env python3
"""本地自动化考试脚本：通过 DSH 手机桥接直接截图/点击，截图只落盘本地，不进入模型上下文。

命令：
  python3 exam_auto.py inspect
  python3 exam_auto.py first-pass [outdir]
  python3 exam_auto.py finish [outdir]

说明：
- first-pass: 打开应用→开始考试→自动完成 Q1-39 选 A→停在 Q40（不答），并生成本地题库匹配结果。
- finish: 读取 outdir/fill_plan.json 与 outdir/overrides.json，答题卡跳第1题，顺序回填1-40，确认0未作答后交卷。
"""
import os, re, sys, json, time, base64, socket
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ocr_match as om

CFG_PATH = '/var/lib/dsh-app/phone/bridge.json'
APP_PKG = 'com.test.android.app.ruian'
DEFAULT_OUT = '/root/workspace/exam_out'


class Bridge:
    def __init__(self):
        cfg = json.load(open(CFG_PATH, encoding='utf-8'))
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(60)
        self.s.connect('\0' + cfg['abstract'])
        self.s.sendall((json.dumps({'dshPhone': 1, 'token': cfg['token']}) + '\n').encode())
        self.buf = b''
        self.next_id = 1
        self._rpc('initialize', {
            'protocolVersion': '2024-11-05', 'capabilities': {},
            'clientInfo': {'name': 'exam-auto', 'version': '0.2'}
        })
        self._notify('notifications/initialized', {})

    def _send(self, obj):
        self.s.sendall((json.dumps(obj, ensure_ascii=False) + '\n').encode())

    def _recv(self):
        while b'\n' not in self.buf:
            d = self.s.recv(262144)
            if not d:
                raise EOFError('bridge closed')
            self.buf += d
        line, self.buf = self.buf.split(b'\n', 1)
        return json.loads(line.decode('utf-8'))

    def _notify(self, method, params):
        self._send({'jsonrpc': '2.0', 'method': method, 'params': params})

    def _rpc(self, method, params):
        mid = self.next_id
        self.next_id += 1
        self._send({'jsonrpc': '2.0', 'id': mid, 'method': method, 'params': params})
        while True:
            msg = self._recv()
            if msg.get('id') == mid:
                if 'error' in msg:
                    raise RuntimeError(str(msg['error']))
                return msg.get('result', {})

    def call(self, name, args=None, timeout=30):
        res = self._rpc('tools/call', {'name': name, 'arguments': args or {}})
        texts, imgs = [], []
        for c in res.get('content', []) or []:
            if c.get('type') == 'text':
                texts.append(c.get('text', ''))
            elif c.get('type') == 'image':
                imgs.append(base64.b64decode(c.get('data', '')))
        text = '\n'.join(texts)
        if res.get('isError'):
            raise RuntimeError(text or 'tool error')
        return text, imgs


def parse_sid(text):
    m = re.search(r'屏幕\s+(s\d+)', text)
    return m.group(1) if m else None


def shot(br, path=None):
    text, imgs = br.call('screen', {'image': True})
    sid = parse_sid(text)
    if path and imgs:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'wb').write(imgs[0])
    return sid, text, (path or None)


def find_id(text, pattern):
    for line in text.splitlines():
        # 同一行可能有两个按钮（如“取消 / 确定”“继续作答 / 立即交卷”），
        # 取匹配文本前面最近的那个 [编号]，不能取行首编号。
        for m in re.finditer(r'\[(\d+)\]([^\[]*)', line):
            if re.search(pattern, m.group(2)):
                return int(m.group(1))
    return None


def sleep(sec):
    time.sleep(sec)


def find_blue_button(img_path):
    im = Image.open(img_path).convert('RGB')
    w, h = im.size
    px = im.load()
    xs, ys = [], []
    for y in range(620, min(h - 80, 1180), 2):
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            # 不同截图里按钮蓝色略有差异，实测有 (18,99,180) 和 (46,98,173)
            if b > 130 and r < 95 and 55 < g < 140 and (b - r) > 55:
                xs.append(x); ys.append(y)
    if len(xs) < 500:
        return None
    # 取主按钮区域的中位中心，过滤零散蓝字
    xs.sort(); ys.sort()
    cx = xs[len(xs)//2]; cy = ys[len(ys)//2]
    # 只接受横向较宽的连续区域
    nearby = [x for x in xs if abs(x - cx) < 200]
    if len(nearby) < 400:
        return None
    return cx, cy


def open_home(br):
    br.call('open', {'app': APP_PKG})
    sleep(1.2)
    for _ in range(3):
        sid, text, _ = shot(br)
        if '开始考试' in text:
            return sid, text
        if '历史成绩' in text or '错题回顾' in text or '法律知识考试' in text:
            br.call('key', {'key': 'back'})
            sleep(0.8)
            continue
        sleep(0.8)
    sid, text, _ = shot(br)
    return sid, text


def start_exam(br):
    sid, text = open_home(br)
    if '开始考试' not in text:
        raise RuntimeError('未在首页找到开始考试：' + text[:300])
    tid = find_id(text, r'开始考试')
    if tid is None:
        raise RuntimeError('开始考试按钮编号未找到')
    br.call('tap', {'screen': sid, 'id': tid})
    sleep(0.8)
    sid, text, _ = shot(br)
    if '确定' in text:
        cid = find_id(text, r'按钮\s*确定')
        if cid is not None:
            br.call('tap', {'screen': sid, 'id': cid})
            sleep(1.2)
    # 等考试页：确认出现 倒计时 或 法律知识考试/40
    for _ in range(5):
        sid, text, _ = shot(br)
        if '倒计时' in text or '立即交卷' in text or '答题卡' in text:
            return sid, text
        sleep(0.8)
    return sid, text


def compute_match(img_path):
    txt = om.ocr(img_path)
    top, second, body = om.match_text(txt)
    return txt, top, second, body


def write_results(outdir, records, threshold=0.60, margin_min=0.12):
    os.makedirs(outdir, exist_ok=True)
    results = []
    for r in records:
        top = r['top']; second = r['second']
        if top is None:
            results.append({
                'exam_no': r['q'], 'status': 'review', 'reason': 'no_match',
                'bank_id': None, 'answer': None, 'type': r['type'],
                'score': 0.0, 'margin': 0.0, 'option_y': r['option_y'],
                'ocr': r['ocr'], 'path': r['path']
            })
            continue
        score, sec, num, ans, j, ratio, stem, options, _ = top
        margin = score - (second[0] if second else 0.0)
        auto = score >= threshold and margin >= margin_min
        results.append({
            'exam_no': r['q'], 'status': 'auto' if auto else 'review',
            'reason': '' if auto else ('low_score' if score < threshold else 'small_margin'),
            'bank_id': f'{sec}#{num}', 'answer': ans, 'type': sec,
            'score': round(score, 3), 'margin': round(margin, 3),
            'jaccard': round(j, 3), 'ratio': round(ratio, 3),
            'option_y': r['option_y'], 'ocr': r['ocr'], 'path': r['path']
        })
    answer_map = {str(r['exam_no']): r['answer'] for r in results if r['status'] == 'auto'}
    option_y_map = {str(r['exam_no']): r['option_y'] for r in results}
    need_review = [r['exam_no'] for r in results if r['status'] != 'auto']
    full = {'question_count': len(results), 'auto_count': len(answer_map),
            'review_count': len(need_review), 'results': results}
    json.dump(full, open(os.path.join(outdir, 'answers.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    json.dump({'answer_map': answer_map, 'option_y_map': option_y_map,
               'need_review': need_review},
              open(os.path.join(outdir, 'fill_plan.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    review = []
    for r in results:
        if r['status'] != 'auto':
            review.append({
                'exam_no': r['exam_no'], 'candidate_bank_id': r['bank_id'],
                'candidate_answer': r['answer'], 'candidate_type': r['type'],
                'score': r['score'], 'margin': r['margin'],
                'ocr_text': r['ocr'],
            })
    json.dump(review, open(os.path.join(outdir, 'review.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, 'batch.txt'), 'w', encoding='utf-8') as f:
        for r in results:
            f.write(f"{r['exam_no']:02d} -> {r['bank_id']} {r['answer']} {r['status']}\n")
    return results


def cmd_first_pass(br, outdir):
    os.makedirs(outdir, exist_ok=True)
    old_override = os.path.join(outdir, 'overrides.json')
    if os.path.exists(old_override):
        os.remove(old_override)
    shots = os.path.join(outdir, 'shots')
    os.makedirs(shots, exist_ok=True)
    sid, text = start_exam(br)
    records = []
    prev_bank = None
    for q in range(1, 40):
        img = os.path.join(shots, f'q{q:02d}.jpg')
        sid, text, _ = shot(br, img)
        txt, top, second, body = compute_match(img)
        sec = top[1] if top else None
        if not sec:
            if '多选' in txt: sec = 'multi'
            elif '判断' in txt: sec = 'judge'
            else: sec = 'single'
        nopts = len(top[7]) if top and top[7] else (2 if sec == 'judge' else 4)
        ys = om.option_centers(img, nopts)
        if len(ys) < nopts:
            raise RuntimeError(f'Q{q} 选项坐标识别不足: {ys}')
        records.append({'q': q, 'ocr': txt, 'top': top, 'second': second,
                        'type': sec, 'option_y': ys, 'path': img})
        prev_bank = (top[1], top[2]) if top else None
        # 点 A
        br.call('tap_xy', {'observation': sid, 'x': 200, 'y': ys[0]})
        sleep(1.0)
        # 不依赖题型猜测：看点击 A 后当前页是否仍是同一道题。
        # 仍是同一题说明停留（多选），检测蓝色“下一题”按钮并点；
        # 已切到下一题说明单选/判断自动跳题，直接继续。
        after = os.path.join(shots, f'q{q:02d}_afterA.jpg')
        sid2, _, _ = shot(br, after)
        txt2, top2, _, _ = compute_match(after)
        same = bool(top and top2 and (top[1], top[2]) == (top2[1], top2[2]))
        if top2 is None and sec == 'multi':
            same = True
        if same:
            btn = find_blue_button(after)
            if not btn:
                raise RuntimeError(f'Q{q} 仍在当前题但未找到下一题按钮')
            br.call('tap_xy', {'observation': sid2, 'x': btn[0], 'y': btn[1]})
            sleep(0.95)
    # Q40 留空
    img40 = os.path.join(shots, 'q40.jpg')
    sid, text, _ = shot(br, img40)
    txt, top, second, body = compute_match(img40)
    sec = top[1] if top else ('judge' if '判断' in txt else 'single')
    nopts = len(top[7]) if top and top[7] else 2
    ys = om.option_centers(img40, nopts)
    records.append({'q': 40, 'ocr': txt, 'top': top, 'second': second,
                    'type': sec, 'option_y': ys, 'path': img40})
    write_results(outdir, records)
    print('FIRST_PASS_DONE', outdir)
    print('REVIEW_QUESTIONS', [r['q'] for r in records if r['top'] is None or (r['top'][0] < 0.60 or (r['second'] and r['top'][0]-r['second'][0] < 0.12))])


def normalize_answer(ans, typ):
    ans = (ans or '').strip()
    if typ == 'judge':
        if ans in ('√', '正确', '对', 'A', 'a'): return 'A'
        if ans in ('×', '错误', '错', 'B', 'b', 'X', 'x'): return 'B'
    ans = ans.upper()
    ans = ''.join(ch for ch in ans if ch in 'ABCD')
    return ans


def is_green(r, g, b):
    return g > 90 and g > r + 30 and g > b + 20


def detect_green_answer(img_path, nopts):
    """错题回顾页用绿色标出正确答案；从左侧选项区检测绿色所在行。"""
    im = Image.open(img_path).convert('RGB')
    w, h = im.size
    px = im.load()
    rows, cur = [], []
    for y in range(300, min(1150, h)):
        c = 0
        for x in range(35, 120):
            r, g, b = px[x, y]
            if (r < 120 and g < 120 and b < 120) or is_green(r, g, b):
                c += 1
        if c >= 2:
            cur.append((y, c))
        elif cur:
            if len(cur) >= 3:
                rows.append(cur)
            cur = []
    if cur and len(cur) >= 3:
        rows.append(cur)
    centers = []
    for grp in rows:
        centers.append(sum(y * c for y, c in grp) // max(1, sum(c for y, c in grp)))
    merged = []
    for y in centers:
        if merged and y - merged[-1] < 45:
            merged[-1] = (merged[-1] + y) // 2
        else:
            merged.append(y)
    opts = merged[-nopts:] if len(merged) >= nopts else merged
    if len(opts) < nopts:
        return ''
    counts = []
    for cy in opts:
        cnt = 0
        for yy in range(max(0, cy - 25), min(h, cy + 25)):
            for x in range(35, 120):
                r, g, b = px[x, yy]
                if is_green(r, g, b):
                    cnt += 1
        counts.append(cnt)
    if not counts or max(counts) < 20:
        return ''
    thresh = max(20, int(max(counts) * 0.25))
    return ''.join('ABCD'[i] for i, c in enumerate(counts) if c >= thresh)


def find_count_id(text, label):
    for line in text.splitlines():
        for m in re.finditer(r'\[(\d+)\]([^\[]*)', line):
            seg = m.group(2)
            mm = re.search(r'(\d+)\s*·\s*' + label, seg)
            if mm:
                return int(m.group(1)), int(mm.group(1))
    return None, None


def fix_wrong_questions(br, outdir):
    """进入错题回顾，读取绿色正确答案；与题库不一致时本地改错并写日志。"""
    os.makedirs(outdir, exist_ok=True)
    sid, text, _ = shot(br)
    if '我的错题' not in text and '错题回顾' not in text:
        cid, cnt = find_count_id(text, r'错题数')
        if cid is None:
            cid, cnt = find_count_id(text, r'看错题')
        if cid is None or cnt == 0:
            return {'checked': 0, 'corrected': 0, 'reason': 'no_wrong_questions'}
        br.call('tap', {'screen': sid, 'id': cid})
        sleep(0.9)
        sid, text, _ = shot(br)
    if '我的错题' not in text and '错题回顾' not in text:
        # 从首页再试一次
        sid_h, text_h = open_home(br)
        cid, cnt = find_count_id(text_h, r'看错题')
        if cid is None or cnt == 0:
            return {'checked': 0, 'corrected': 0, 'reason': 'no_wrong_questions'}
        br.call('tap', {'screen': sid_h, 'id': cid})
        sleep(0.9)
        sid, text, _ = shot(br)
    m = re.search(r'我的错题\s*·\s*(\d+)/\s*·\s*(\d+)', text)
    total = int(m.group(2)) if m else 1
    checked = corrected = 0
    changes = []
    current_top = None
    for i in range(1, total + 1):
        img = os.path.join(outdir, f'wrong_{i}.jpg')
        sid, text, _ = shot(br, img)
        txt = om.ocr(img)
        top, second, body = om.match_text(txt)
        if not top or top[0] < 0.45:
            continue
        bank_id = f'{top[1]}#{top[2]}'
        nopts = len(top[7]) if top[7] else (2 if top[1] == 'judge' else 4)
        green_ans = detect_green_answer(img, nopts)
        if not green_ans:
            continue
        checked += 1
        old = om.bank_by_id.get(bank_id, {}).get('answer')
        if green_ans != old:
            changed, old2 = om.update_bank_answer(bank_id, green_ans, ocr_text=txt, source='wrong_review')
            if changed:
                corrected += 1
                changes.append({'bank_id': bank_id, 'old': old2, 'new': green_ans})
        current_top = top
        if i < total:
            # 尝试横向滑到下一道错题；若未变化则停止，避免重复处理同一题
            br.call('tap_xy', {'observation': sid, 'x': 520, 'y': 650,
                               'action': 'swipe', 'x2': 70, 'y2': 650, 'duration_ms': 450})
            sleep(0.8)
            nxt = os.path.join(outdir, f'wrong_next_{i}.jpg')
            sid2, text2, _ = shot(br, nxt)
            txt2 = om.ocr(nxt)
            top2, _, _ = om.match_text(txt2)
            same = bool(current_top and top2 and (top2[1], top2[2]) == (current_top[1], current_top[2]))
            if same:
                break
    # 回到历史成绩页或首页
    for _ in range(2):
        sid, text, _ = shot(br)
        if '历史成绩' in text or '开始考试' in text:
            break
        br.call('key', {'key': 'back'})
        sleep(0.7)
    return {'checked': checked, 'corrected': corrected, 'changes': changes, 'wrong_total': total}


def fill_one(br, ans, typ, ys, sid, img_tmp):
    if typ == 'multi':
        correct = set(ans)
        # 保留或取消初始 A
        if 'A' not in correct:
            br.call('tap_xy', {'observation': sid, 'x': 220, 'y': ys[0]})
            sleep(0.45)
        for i, L in enumerate('ABCD'):
            if L == 'A' or L not in correct: continue
            sid2, _, _ = shot(br)
            br.call('tap_xy', {'observation': sid2, 'x': 220, 'y': ys[i]})
            sleep(0.45)
        sid2, _, _ = shot(br, img_tmp)
        btn = find_blue_button(img_tmp)
        if not btn:
            raise RuntimeError('多选下一题按钮未找到')
        br.call('tap_xy', {'observation': sid2, 'x': btn[0], 'y': btn[1]})
        sleep(0.8)
    else:
        idx = 'ABCD'.index(ans[0])
        br.call('tap_xy', {'observation': sid, 'x': 200, 'y': ys[idx]})
        sleep(0.85)


def cmd_finish(br, outdir):
    plan = json.load(open(os.path.join(outdir, 'fill_plan.json'), encoding='utf-8'))
    answers = dict(plan['answer_map'])
    overrides = {}
    op = os.path.join(outdir, 'overrides.json')
    if os.path.exists(op):
        overrides = json.load(open(op, encoding='utf-8'))
        answers.update({str(k): v for k, v in overrides.items()})
    full = json.load(open(os.path.join(outdir, 'answers.json'), encoding='utf-8'))
    res_by_q = {r['exam_no']: r for r in full['results']}
    missing = [q for q in range(1, 41) if str(q) not in answers]
    if missing:
        raise RuntimeError('缺少答案: ' + str(missing))
    # Q40 当前：打开答题卡
    sid, text, _ = shot(br)
    cid = find_id(text, r'答题卡')
    if cid is not None:
        br.call('tap', {'screen': sid, 'id': cid})
    else:
        br.call('tap_xy', {'observation': sid, 'x': 55, 'y': 1247})
    sleep(0.8)
    sid, text, _ = shot(br)
    q1 = find_id(text, r'按钮\s*1\b')
    if q1 is None:
        # 答题卡未打开时再尝试一次底部坐标
        br.call('tap_xy', {'observation': sid, 'x': 55, 'y': 1247})
        sleep(0.8)
        sid, text, _ = shot(br)
        q1 = find_id(text, r'按钮\s*1\b')
    if q1 is None:
        raise RuntimeError('答题卡未打开或未找到第1题按钮')
    br.call('tap', {'screen': sid, 'id': q1})
    sleep(0.8)
    tmp_img = os.path.join(outdir, 'finish_tmp.jpg')
    for q in range(1, 41):
        typ = res_by_q[q]['type']
        ys = res_by_q[q]['option_y']
        raw_ans = answers[str(q)]
        ans = normalize_answer(raw_ans, typ)
        if not ans:
            raise RuntimeError(f'Q{q} 答案无效: {raw_ans}')
        # 每次操作前取新截图，满足“一张图一次坐标手势”
        sid, text, _ = shot(br)
        fill_one(br, ans, typ, ys, sid, tmp_img)
        if q == 40:
            break
    # Q40 后出现确认弹窗
    sleep(1.0)
    sid, text, _ = shot(br, os.path.join(outdir, 'confirm.jpg'))
    if '确认交卷' not in text and '未作答' not in text:
        # 若最后一道题没有自动弹窗，先点页面上的“立即交卷”
        bid = find_id(text, r'立即交卷')
        if bid is not None:
            br.call('tap', {'screen': sid, 'id': bid})
            sleep(0.9)
            sid, text, _ = shot(br, os.path.join(outdir, 'confirm.jpg'))
        if '确认交卷' not in text and '未作答' not in text:
            sid, text, _ = shot(br)
    if '确认交卷' not in text and '未作答' not in text:
        raise RuntimeError('未出现交卷确认弹窗：' + text[:300])
    m = re.search(r'(\d+)\s*·?\s*未作答', text)
    if not m or m.group(1) != '0':
        raise RuntimeError('存在未作答或无法确认未作答数：' + text[:300])
    sub = find_id(text, r'按钮\s*立即交卷')
    if sub is None:
        raise RuntimeError('未找到立即交卷按钮')
    br.call('tap', {'screen': sid, 'id': sub})
    sleep(1.5)
    sid, text, _ = shot(br, os.path.join(outdir, 'result.jpg'))
    for _ in range(4):
        if '考试最高得分' in text or '恭喜' in text or '剩余次数' in text:
            break
        sleep(0.7)
        sid, text, _ = shot(br, os.path.join(outdir, 'result.jpg'))
    score = None; remain = None; passed = None
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if '考试最高得分' in l:
            for j in range(i+1, min(i+5, len(lines))):
                # 去掉 [12] 这类元素编号，避免把编号误当成分数
                clean_line = re.sub(r'\[\d+\]', '', lines[j])
                mm = re.search(r'文本\s*(\d+(?:\.\d+)?)', clean_line)
                if mm:
                    score = mm.group(1); break
        if '合格' in l and '恭喜' in l:
            passed = '合格'
        mm = re.search(r'剩余次数[:：]?\s*(\d+)', l)
        if mm:
            remain = mm.group(1)
    # 历史成绩确认
    hid = find_id(text, r'历史成绩')
    if hid is not None:
        br.call('tap', {'screen': sid, 'id': hid})
        sleep(0.9)
        sid, hist_text, _ = shot(br, os.path.join(outdir, 'history.jpg'))
    else:
        hist_text = text
    # 新增环节：进入错题集，用绿色正确答案校正题库中不一致的答案
    try:
        wrong_fix = fix_wrong_questions(br, outdir)
    except Exception as e:
        wrong_fix = {'error': str(e)}
    result = {'score': score, 'passed': passed or ('合格' if '合格' in text else None),
              'remaining': remain, 'result_text': text, 'history_text': hist_text,
              'wrong_review_fix': wrong_fix}
    # 本次模型复核确认过的题，写入 skill 的复核补充题库，供后续直接命中
    try:
        review_path = os.path.join(outdir, 'review.json')
        if os.path.exists(review_path) and overrides:
            review = json.load(open(review_path, encoding='utf-8'))
            entries = []
            for x in review:
                n = str(x.get('exam_no'))
                if n in overrides:
                    entries.append({
                        'bank_id': x.get('candidate_bank_id'),
                        'answer': overrides[n],
                        'type': x.get('candidate_type') or '',
                        'ocr_text': x.get('ocr_text') or '',
                        'source': 'model_review',
                    })
            result['supplement_added'] = om.remember_supplement(entries)
    except Exception as e:
        result['supplement_error'] = str(e)
    json.dump(result, open(os.path.join(outdir, 'result.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print(f"{score} / {result['passed']} / 剩余{remain}次")


def cmd_inspect(br):
    br.call('open', {'app': APP_PKG}); sleep(1.2)
    sid, text, _ = shot(br, '/root/workspace/inspect.jpg')
    print('SCREEN', sid)
    print(text[:1200])


def cmd_fix_wrong(br, outdir):
    info = fix_wrong_questions(br, outdir)
    json.dump(info, open(os.path.join(outdir, 'wrong_fix.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print(json.dumps(info, ensure_ascii=False))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'inspect'
    outdir = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUT
    br = Bridge()
    if cmd == 'inspect':
        cmd_inspect(br)
    elif cmd == 'first-pass':
        cmd_first_pass(br, outdir)
    elif cmd == 'finish':
        cmd_finish(br, outdir)
    elif cmd == 'fix-wrong':
        cmd_fix_wrong(br, outdir)
    else:
        raise SystemExit('unknown command')

if __name__ == '__main__':
    main()
