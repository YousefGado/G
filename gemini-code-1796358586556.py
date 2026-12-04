"""بوت ألعاب لديسكورد - يحتاج: pip install -U discord.py Pillow arabic-reshaper python-bidi"""
import asyncio
import json
import os
import random
import time
from pathlib import Path

import discord
from discord import app_commands

from cards import build_card
import party
import systems

BASE = Path(__file__).parent
SCORES_FILE = BASE / "scores.json"
DEFAULT_TOKEN = "MTU3ODI1NzA4MDc2MTE5NjYxNQ.G3-Ruw.HtR8IPnA1M7VlWuqLAzNJa1CdCtoRcdUeb7Q-w"


# ================= النقاط =================
def load_scores():
    try:
        return json.loads(SCORES_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


scores = load_scores()


def save_scores():
    SCORES_FILE.write_text(json.dumps(scores, ensure_ascii=False), encoding="utf-8")


def add_points(guild_id, user_id, pts):
    guild = scores.setdefault(str(guild_id), {})
    guild[str(user_id)] = max(0, guild.get(str(user_id), 0) + pts)
    save_scores()


def win(i: discord.Interaction, user, pts):
    bonus = systems.record_win(i.guild_id, user.id)
    add_points(i.guild_id, user.id, pts + bonus)
    systems.schedule_roles(i.guild, user.id, scores[str(i.guild_id)])
    extra = f" (منهم {bonus} مكافأة سلسلة 🔥)" if bonus else ""
    return f"🎉 {user.mention} كسب **{pts + bonus}** نقطة!{extra}"


# ================= أساس الأزرار =================
class Button(discord.ui.Button):
    def __init__(self, handler, **kwargs):
        super().__init__(**kwargs)
        self.handler = handler

    async def callback(self, i: discord.Interaction):
        await self.handler(i, self)


class GameView(discord.ui.View):
    def __init__(self, *players, timeout=180):
        super().__init__(timeout=timeout)
        self.players = {p.id for p in players}

    async def interaction_check(self, i):
        if i.guild_id and i.user.id in systems.guild_data(i.guild_id)["config"]["banned"]:
            await i.response.send_message("انت ممنوع من الألعاب.", ephemeral=True)
            return False
        role_ids = {r.id for r in getattr(i.user, "roles", [])}
        if i.guild_id and (reason := systems.check(i.guild_id, i.channel_id, i.user.id, role_ids, None)):
            await i.response.send_message(reason, ephemeral=True)
            return False
        if self.players and i.user.id not in self.players:
            await i.response.send_message("دي مش لعبتك 😅 ابدأ لعبة جديدة.", ephemeral=True)
            return False
        return True

    def add(self, handler, **kwargs):
        button = Button(handler, **kwargs)
        self.add_item(button)
        return button

    def lock(self):
        for item in self.children:
            item.disabled = True
        self.stop()


class AnswerModal(discord.ui.Modal):
    def __init__(self, title, label, handler):
        super().__init__(title=title)
        self.handler = handler
        self.answer = discord.ui.TextInput(label=label, max_length=30)
        self.add_item(self.answer)

    async def on_submit(self, i):
        await self.handler(i, self.answer.value.strip())


def normalize(text):
    return text.strip().translate(str.maketrans("أإآى", "اااي"))


bot_intents = discord.Intents.default()


class GameTree(app_commands.CommandTree):
    async def interaction_check(self, i):
        game = i.command.name if i.command else None
        if game not in systems.GAMES or not i.guild_id:
            return True
        role_ids = {r.id for r in getattr(i.user, "roles", [])}
        reason = systems.check(i.guild_id, i.channel_id, i.user.id, role_ids, game)
        if reason:
            await i.response.send_message(reason, ephemeral=True)
            return False
        systems.record_start(i.guild_id, i.user.id, game)
        return True


class GameBot(discord.Client):
    def __init__(self):
        super().__init__(intents=bot_intents)
        self.tree = GameTree(self)

    async def setup_hook(self):
        await self.tree.sync()


bot = GameBot()
cmd = bot.tree.command


def valid_opponent(i, opponent):
    return opponent is None or (not opponent.bot and opponent.id != i.user.id)


# ================= ألعاب الحظ =================
@cmd(name="dice", description="ارمي النرد")
async def dice(i: discord.Interaction):
    await i.response.send_message(f"🎲 طلعلك: **{random.randint(1, 6)}**")


@cmd(name="coin", description="ملك ولا كتابة")
async def coin(i: discord.Interaction):
    await i.response.send_message(f"🪙 {random.choice(['ملك', 'كتابة'])}")


@cmd(name="8ball", description="اسأل الكرة السحرية")
async def eightball(i: discord.Interaction, question: str):
    answer = random.choice(["أكيد ✅", "لأ ❌", "غالباً", "اسأل تاني بعدين", "مستحيل", "احتمال كبير"])
    await i.response.send_message(
        f"❓ {question[:1500]}\n🎱 {answer}", allowed_mentions=discord.AllowedMentions.none())


@cmd(name="slots", description="ماكينة الحظ")
@app_commands.guild_only()
@app_commands.checks.cooldown(1, 30)
async def slots(i: discord.Interaction):
    reel = [random.choice("🍒🍋🍇⭐💎") for _ in range(3)]
    text = " | ".join(reel)
    if len(set(reel)) == 1:
        text += "\n" + win(i, i.user, 20)
    elif len(set(reel)) == 2:
        text += "\n" + win(i, i.user, 2)
    else:
        text += "\nحظ أوفر 😅"
    await i.response.send_message(text)


# ================= حجر ورقة مقص =================
@cmd(name="rps", description="حجر ورقة مقص")
@app_commands.guild_only()
async def rps(i: discord.Interaction):
    beats = {"🪨": "✂️", "📄": "🪨", "✂️": "📄"}
    view = GameView(i.user)

    async def play(it, button):
        you, me = str(button.emoji), random.choice(list(beats))
        if you == me:
            result = "تعادل 🤝"
        elif beats[you] == me:
            result = win(it, it.user, 3)
        else:
            result = "أنا كسبت 😎"
        view.lock()
        await it.response.edit_message(content=f"انت {you} ضد {me}\n{result}", view=view)

    for emoji in beats:
        view.add(play, emoji=emoji)
    await i.response.send_message("اختار:", view=view)


# ================= XO =================
LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def xo_winner(board):
    return next((board[a] for a, b, c in LINES if board[a] and board[a] == board[b] == board[c]), None)


@cmd(name="xo", description="لعبة XO ضد صاحبك أو ضد البوت")
@app_commands.guild_only()
async def xo(i: discord.Interaction, opponent: discord.Member = None):
    if not valid_opponent(i, opponent):
        return await i.response.send_message("اختار لاعب تاني، أو سيبها فاضية.", ephemeral=True)
    players = [i.user, opponent]
    view = GameView(*[p for p in players if p])
    board, turn, buttons = [None] * 9, [0], []

    def mark(pos, symbol):
        board[pos] = symbol
        buttons[pos].label = symbol
        buttons[pos].disabled = True
        buttons[pos].style = discord.ButtonStyle.danger if symbol == "X" else discord.ButtonStyle.success

    def bot_move():
        free = [p for p in range(9) if not board[p]]
        for symbol in ("O", "X"):
            for p in free:
                trial = board.copy()
                trial[p] = symbol
                if xo_winner(trial):
                    return p
        return 4 if 4 in free else random.choice(free)

    async def play(it, button):
        current = players[turn[0]]
        if it.user.id != current.id:
            return await it.response.send_message("استنى دورك.", ephemeral=True)
        mark(buttons.index(button), "XO"[turn[0]])
        if opponent:
            turn[0] ^= 1
        elif not xo_winner(board) and not all(board):
            mark(bot_move(), "O")
        symbol = xo_winner(board)
        if symbol:
            winner = players["XO".index(symbol)]
            text = win(it, winner, 5) if winner else "أنا كسبت 😎"
        elif all(board):
            text = "تعادل 🤝"
        else:
            text = f"دور {players[turn[0]].mention}"
        if symbol or all(board):
            view.lock()
        await it.response.edit_message(content=text, view=view)

    for p in range(9):
        buttons.append(view.add(play, label="\u200b", row=p // 3))
    await i.response.send_message(f"دور {i.user.mention} (X)", view=view)


# ================= أربعة في صف =================
@cmd(name="connect4", description="أربعة في صف ضد صاحبك")
@app_commands.guild_only()
async def connect4(i: discord.Interaction, opponent: discord.Member):
    if not valid_opponent(i, opponent):
        return await i.response.send_message("اختار لاعب تاني.", ephemeral=True)
    players, pieces = [i.user, opponent], ["🔴", "🟡"]
    grid = [["⚫"] * 7 for _ in range(6)]
    turn = [0]
    view = GameView(*players, timeout=600)

    def draw():
        return "\n".join("".join(row) for row in grid) + "\n1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣"

    def connected(piece):
        return any(
            all(0 <= r + k * dr < 6 and 0 <= c + k * dc < 7 and grid[r + k * dr][c + k * dc] == piece
                for k in range(4))
            for r in range(6) for c in range(7) for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)))

    async def play(it, button):
        if it.user.id != players[turn[0]].id:
            return await it.response.send_message("استنى دورك.", ephemeral=True)
        col, piece = int(button.label) - 1, pieces[turn[0]]
        row = next(r for r in range(5, -1, -1) if grid[r][col] == "⚫")
        grid[row][col] = piece
        button.disabled = grid[0][col] != "⚫"
        if connected(piece):
            text = win(it, it.user, 8)
            view.lock()
        elif all(cell != "⚫" for cell in grid[0]):
            text = "تعادل 🤝"
            view.lock()
        else:
            turn[0] ^= 1
            text = f"دور {players[turn[0]].mention} {pieces[turn[0]]}"
        await it.response.edit_message(content=f"{draw()}\n{text}", view=view)

    for c in range(7):
        view.add(play, label=str(c + 1), row=c // 4)
    await i.response.send_message(f"{draw()}\nدور {i.user.mention} 🔴", view=view)


# ================= تخمين الرقم =================
@cmd(name="guess", description="خمن الرقم من 1 لـ 100")
@app_commands.guild_only()
async def guess(i: discord.Interaction):
    secret, tries = random.randint(1, 100), [7]
    view = GameView(i.user)

    async def submit(it, value):
        if view.is_finished():
            return await it.response.send_message("اللعبة خلصت.", ephemeral=True)
        if not value.isdecimal() or not 1 <= int(value) <= 100:
            return await it.response.send_message("اكتب رقم من 1 لـ 100.", ephemeral=True)
        number = int(value)
        tries[0] -= 1
        if number == secret:
            text = win(it, it.user, tries[0] + 3)
            view.lock()
        elif tries[0] == 0:
            text = f"خسرت! الرقم كان **{secret}**"
            view.lock()
        else:
            hint = "أكبر ⬆️" if secret > number else "أصغر ⬇️"
            text = f"{number}: الرقم {hint} | فاضل {tries[0]} محاولات"
        await it.response.edit_message(content=text, view=view)

    async def ask(it, button):
        await it.response.send_modal(AnswerModal("خمن", "رقم من 1 لـ 100", submit))

    view.add(ask, label="خمن", style=discord.ButtonStyle.primary)
    await i.response.send_message("فكرت في رقم من 1 لـ 100، معاك 7 محاولات.", view=view)


# ================= الرجل المشنوق =================
WORDS = ["مدرسة", "طيارة", "برتقال", "حاسوب", "مستشفى", "شجرة", "تمساح", "زرافة",
         "مفتاح", "سفينة", "بطيخ", "مكتبة", "صحراء", "قطار", "فراشة", "نظارة"]


@cmd(name="hangman", description="خمن الكلمة حرف حرف")
@app_commands.guild_only()
async def hangman(i: discord.Interaction):
    word = random.choice(WORDS)
    plain, found, wrong = normalize(word), set(), set()
    view = GameView(i.user, timeout=300)

    def draw():
        shown = " ".join(c if normalize(c) in found else "ـ" for c in word)
        return f"**{shown}**\n{'❤️' * (6 - len(wrong))}\nغلط: {' '.join(sorted(wrong)) or '-'}"

    async def submit(it, value):
        letter = normalize(value)
        if view.is_finished() or len(letter) != 1 or not "ء" <= letter <= "ي":
            return await it.response.send_message("اكتب حرف عربي واحد.", ephemeral=True)
        (found if letter in plain else wrong).add(letter)
        text = draw()
        if set(plain) <= found:
            text += "\n" + win(it, it.user, 6)
            view.lock()
        elif len(wrong) >= 6:
            text += f"\nخسرت! الكلمة: **{word}**"
            view.lock()
        await it.response.edit_message(content=text, view=view)

    async def ask(it, button):
        await it.response.send_modal(AnswerModal("حرف", "اكتب حرف واحد", submit))

    view.add(ask, label="اختار حرف", style=discord.ButtonStyle.primary)
    await i.response.send_message(draw(), view=view)


# ================= أسئلة (أي حد يجاوب) =================
async def quiz(i, question, correct, options, pts):
    """أول إجابة صح تكسب، وكل لاعب له محاولة واحدة."""
    seconds = systems.guild_data(i.guild_id)["config"]["answer_time"]
    view = GameView(timeout=seconds)
    tried = set()
    start = time.monotonic()

    async def pick(it, button):
        if view.is_finished():
            return await it.response.send_message("السؤال خلص.", ephemeral=True)
        if it.user.id in tried:
            return await it.response.send_message("ليك محاولة واحدة بس.", ephemeral=True)
        tried.add(it.user.id)
        if button.label != correct:
            return await it.response.send_message("غلط ❌", ephemeral=True)
        view.lock()
        elapsed = time.monotonic() - start
        systems.record_time(it.guild_id, it.user.id, elapsed)
        await it.response.edit_message(
            content=f"{question}\n✅ **{correct}** ⚡ {elapsed:.2f}ث\n{win(it, it.user, pts)}", view=view)

    for option in random.sample(options, len(options)):
        view.add(pick, label=option, style=discord.ButtonStyle.primary)
    card = build_card("سؤال سريع", question, f"معاكم {seconds} ثانية")
    if card:
        await i.response.send_message(content=f"⏱️ معاكم {seconds} ثانية", file=card, view=view)
    else:
        await i.response.send_message(f"{question}\n⏱️ معاكم {seconds} ثانية", view=view)
    if await view.wait():
        view.lock()
        await i.edit_original_response(content=f"{question}\n⌛ الإجابة: **{correct}**", view=view)


TRIVIA = [
    ("عاصمة أستراليا؟", "كانبرا", ["سيدني", "ملبورن", "بيرث"]),
    ("أكبر كوكب في المجموعة الشمسية؟", "المشتري", ["زحل", "الأرض", "نبتون"]),
    ("أطول نهر في أفريقيا؟", "النيل", ["الكونغو", "النيجر", "الزمبيزي"]),
    ("كام عدد عظام الإنسان البالغ؟", "206", ["180", "230", "300"]),
    ("الرمز الكيميائي للذهب؟", "Au", ["Ag", "Gd", "Go"]),
    ("أسرع حيوان بري؟", "الفهد", ["الأسد", "الحصان", "الغزال"]),
    ("بني الأهرامات مين؟", "المصريين القدماء", ["الرومان", "الإغريق", "الفرس"]),
    ("أكبر محيط في العالم؟", "الهادي", ["الأطلسي", "الهندي", "المتجمد الشمالي"]),
]

EMOJI_PUZZLES = [
    ("🕷️👨", "الرجل العنكبوت", ["الرجل الوطواط", "الرجل النملة", "الرجل الحديدي"]),
    ("🌧️🏹", "قوس قزح", ["برق ورعد", "صيد", "عاصفة"]),
    ("☀️🌻", "عباد الشمس", ["ورد بلدي", "ياسمين", "فل"]),
    ("🐪🚢", "سفينة الصحراء", ["مركب شراعي", "قافلة", "رحلة بحرية"]),
    ("🍯🌙", "شهر العسل", ["ليلة القدر", "عسل أسود", "قمر الدين"]),
]


@cmd(name="trivia", description="سؤال معلومات عامة")
@app_commands.guild_only()
async def trivia(i: discord.Interaction):
    q, correct, others = random.choice(TRIVIA)
    await quiz(i, f"🧠 {q}", correct, [correct, *others], 4)


@cmd(name="emoji", description="خمن من الإيموجي")
@app_commands.guild_only()
async def emoji_game(i: discord.Interaction):
    q, correct, others = random.choice(EMOJI_PUZZLES)
    await quiz(i, f"🤔 خمن: {q}", correct, [correct, *others], 3)


@cmd(name="math", description="تحدي الحساب السريع")
@app_commands.guild_only()
async def math_game(i: discord.Interaction):
    a, b, op = random.randint(5, 30), random.randint(2, 12), random.choice("+-×")
    result = {"+": a + b, "-": a - b, "×": a * b}[op]
    wrong = random.sample([result + d for d in (-10, -2, -1, 1, 2, 10)], 3)
    await quiz(i, f"🔢 \u2066{a} {op} {b}\u2069 = ؟", str(result), [str(n) for n in [result, *wrong]], 3)


@cmd(name="scramble", description="رتب الحروف")
@app_commands.guild_only()
async def scramble(i: discord.Interaction):
    word = random.choice(WORDS)
    mixed = word
    while mixed == word:
        mixed = "".join(random.sample(word, len(word)))
    others = random.sample([w for w in WORDS if w != word], 3)
    await quiz(i, f"🔀 رتب: **{' '.join(mixed)}**", word, [word, *others], 3)


# ================= سرعة رد الفعل =================
@cmd(name="reaction", description="مين أسرع واحد يضغط")
@app_commands.guild_only()
async def reaction(i: discord.Interaction):
    view = GameView(timeout=60)
    start = [None]

    async def press(it, button):
        if view.is_finished():
            return await it.response.send_message("خلصت.", ephemeral=True)
        if start[0] is None:
            return await it.response.send_message("بدري! استنى الأخضر 😂", ephemeral=True)
        elapsed = time.monotonic() - start[0]
        view.lock()
        await it.response.edit_message(content=f"⚡ {elapsed:.2f} ثانية\n{win(it, it.user, 3)}", view=view)

    button = view.add(press, label="استنى...", style=discord.ButtonStyle.danger)
    await i.response.send_message("اضغط أول ما الزرار يبقى أخضر!", view=view)
    await asyncio.sleep(random.uniform(2, 7))
    button.label, button.style = "اضغط!", discord.ButtonStyle.success
    await i.edit_original_response(view=view)
    start[0] = time.monotonic()


# ================= أعلى ولا أقل =================
@cmd(name="highlow", description="الرقم الجاي أعلى ولا أقل؟")
@app_commands.guild_only()
async def highlow(i: discord.Interaction):
    current, streak = [random.randint(1, 100)], [0]
    view = GameView(i.user)

    async def play(it, button):
        new = random.choice([n for n in range(1, 101) if n != current[0]])
        correct = (new > current[0]) == (button.label == "أعلى")
        current[0] = new
        if correct:
            streak[0] += 1
            text = f"✅ الرقم: **{new}** | سلسلة: {streak[0]}"
        else:
            add_points(it.guild_id, it.user.id, streak[0])
            text = f"❌ الرقم: **{new}** | كسبت {streak[0]} نقطة"
            view.lock()
        await it.response.edit_message(content=text, view=view)

    async def stop(it, button):
        add_points(it.guild_id, it.user.id, streak[0])
        view.lock()
        await it.response.edit_message(content=f"💰 سحبت {streak[0]} نقطة", view=view)

    view.add(play, label="أعلى", emoji="⬆️")
    view.add(play, label="أقل", emoji="⬇️")
    view.add(stop, label="اسحب النقاط", style=discord.ButtonStyle.success)
    await i.response.send_message(f"الرقم: **{current[0]}** (من 1 لـ 100)", view=view)


# ================= بلاك جاك =================
def hand_value(hand):
    total = sum(11 if c == "A" else 10 if c in ("J", "Q", "K") else int(c) for c in hand)
    aces = hand.count("A")
    while total > 21 and aces:
        total, aces = total - 10, aces - 1
    return total


@cmd(name="blackjack", description="21 ضد البوت")
@app_commands.guild_only()
async def blackjack(i: discord.Interaction):
    deck = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"] * 4
    random.shuffle(deck)
    you, me = [deck.pop(), deck.pop()], [deck.pop(), deck.pop()]
    view = GameView(i.user)

    def draw(reveal=False):
        mine = f"{', '.join(me)} ({hand_value(me)})" if reveal else f"{me[0]}, ❓"
        return f"🃏 ورقك: {', '.join(you)} ({hand_value(you)})\n🤖 ورقي: {mine}"

    async def finish(it):
        while hand_value(me) < 17:
            me.append(deck.pop())
        y, m = hand_value(you), hand_value(me)
        if y > 21:
            result = "عديت 21، خسرت 💥"
        elif m > 21 or y > m:
            result = win(it, it.user, 5)
        elif y == m:
            result = "تعادل 🤝"
        else:
            result = "أنا كسبت 😎"
        view.lock()
        await it.response.edit_message(content=f"{draw(True)}\n{result}", view=view)

    async def hit(it, button):
        you.append(deck.pop())
        if hand_value(you) >= 21:
            return await finish(it)
        await it.response.edit_message(content=draw(), view=view)

    async def stand(it, button):
        await finish(it)

    view.add(hit, label="اسحب ورقة", style=discord.ButtonStyle.primary)
    view.add(stand, label="كفاية")
    await i.response.send_message(draw(), view=view)


# ================= لعبة الذاكرة =================
@cmd(name="memory", description="لاقي الأزواج المتشابهة")
@app_commands.guild_only()
async def memory(i: discord.Interaction):
    cards = list("🍎🍌🍇🍉🍓🍒🥝🍍") * 2
    random.shuffle(cards)
    view = GameView(i.user, timeout=300)
    buttons, picked, moves, busy = [], [], [0], [False]

    async def flip(it, button):
        if busy[0] or button in picked or button.disabled:
            return await it.response.defer()
        button.emoji, button.label = cards[buttons.index(button)], None
        picked.append(button)
        if len(picked) < 2:
            return await it.response.edit_message(view=view)
        moves[0] += 1
        first, second = picked
        if str(first.emoji) == str(second.emoji):
            first.disabled = second.disabled = True
            picked.clear()
            if all(b.disabled for b in buttons):
                view.stop()
                text = f"خلصت في {moves[0]} حركة\n{win(it, it.user, max(3, 20 - moves[0]))}"
                return await it.response.edit_message(content=text, view=view)
            return await it.response.edit_message(view=view)
        busy[0] = True
        await it.response.edit_message(view=view)
        await asyncio.sleep(1.2)
        for b in picked:
            b.emoji, b.label = None, "?"
        picked.clear()
        await it.edit_original_response(view=view)
        busy[0] = False

    for p in range(16):
        buttons.append(view.add(flip, label="?", row=p // 4))
    await i.response.send_message("🧩 لاقي الأزواج:", view=view)


# ================= كانسة الألغام =================
@cmd(name="mines", description="كانسة الألغام")
async def mines(i: discord.Interaction):
    size, bombs = 6, set(random.sample(range(36), 6))
    nums = ["0️⃣", "1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]

    def cell(r, c):
        if r * size + c in bombs:
            return "💣"
        return nums[sum((r + dr) * size + c + dc in bombs
                        for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                        if 0 <= r + dr < size and 0 <= c + dc < size)]

    board = "\n".join("".join(f"||{cell(r, c)}||" for c in range(size)) for r in range(size))
    await i.response.send_message(f"💣 فيه 6 ألغام\n{board}")


# ================= أعلام وعواصم وفوازير =================
FLAGS = {"🇪🇬": "مصر", "🇸🇦": "السعودية", "🇲🇦": "المغرب", "🇯🇵": "اليابان", "🇧🇷": "البرازيل",
         "🇫🇷": "فرنسا", "🇩🇪": "ألمانيا", "🇮🇹": "إيطاليا", "🇨🇦": "كندا", "🇹🇷": "تركيا"}
CAPITALS = {"مصر": "القاهرة", "اليابان": "طوكيو", "المغرب": "الرباط", "كندا": "أوتاوا",
            "تركيا": "أنقرة", "البرازيل": "برازيليا", "العراق": "بغداد", "الأردن": "عمّان"}
RIDDLES = [
    ("له أسنان ومبيعضش؟", "المشط", ["المنشار الكهربا", "التمساح", "القفل"]),
    ("كل ما تاخد منه يكبر؟", "الحفرة", ["البحر", "الشجرة", "الفلوس"]),
    ("بيمشي من غير رجلين ويبكي من غير عينين؟", "السحاب", ["القطر", "الشمعة", "الهوا"]),
    ("له رقبة ومالوش راس؟", "الإزازة", ["الزرافة", "الكرسي", "الجزمة"]),
]


async def pick_quiz(i, title, table):
    key = random.choice(list(table))
    others = random.sample([v for k, v in table.items() if k != key], 3)
    await quiz(i, f"{title} {key}", table[key], [table[key], *others], 3)


@cmd(name="flags", description="خمن علم الدولة")
@app_commands.guild_only()
async def flags(i: discord.Interaction):
    await pick_quiz(i, "🏳️ علم مين ده؟", FLAGS)


@cmd(name="capitals", description="خمن العاصمة")
@app_commands.guild_only()
async def capitals(i: discord.Interaction):
    await pick_quiz(i, "🏙️ إيه عاصمة", CAPITALS)


@cmd(name="riddle", description="فوازير")
@app_commands.guild_only()
async def riddle(i: discord.Interaction):
    q, correct, others = random.choice(RIDDLES)
    await quiz(i, f"🧐 {q}", correct, [correct, *others], 4)


@cmd(name="odd", description="لاقي الإيموجي المختلف")
@app_commands.guild_only()
async def odd(i: discord.Interaction):
    same, different = random.choice([("😀", "😃"), ("🌕", "🌝"), ("🐶", "🐕"), ("🍊", "🍑")])
    cells = [same] * 25
    pos = random.randrange(25)
    cells[pos] = different
    grid = "\n".join("".join(cells[r:r + 5]) for r in range(0, 25, 5))
    row, col = pos // 5 + 1, pos % 5 + 1
    correct = f"صف {row} عمود {col}"
    all_spots = [f"صف {r} عمود {c}" for r in range(1, 6) for c in range(1, 6)]
    others = random.sample([s for s in all_spots if s != correct], 3)
    await quiz(i, f"🔍 فين المختلف؟ (العد من فوق ومن الشمال)\n{grid}", correct, [correct, *others], 3)


# ================= لعبة العيدان =================
@cmd(name="sticks", description="اللي ياخد آخر عود يخسر")
@app_commands.guild_only()
async def sticks(i: discord.Interaction):
    left = [15]
    view = GameView(i.user)

    async def take(it, button):
        n = int(button.label)
        if n > left[0]:
            return await it.response.send_message("مفيش عيدان كفاية.", ephemeral=True)
        left[0] -= n
        if left[0] == 0:
            view.lock()
            return await it.response.edit_message(content="خدت آخر عود، خسرت 😅", view=view)
        mine = (left[0] - 1) % 4 or random.randint(1, min(3, left[0]))
        left[0] -= mine
        if left[0] == 0:
            view.lock()
            text = f"أنا خدت آخر عود\n{win(it, it.user, 10)}"
        else:
            text = f"أنا خدت {mine}\n{'🥢' * left[0]} ({left[0]})"
        await it.response.edit_message(content=text, view=view)

    for n in (1, 2, 3):
        view.add(take, label=str(n))
    await i.response.send_message(f"خد من 1 لـ 3، واللي ياخد الأخير يخسر\n{'🥢' * 15} (15)", view=view)


# ================= ركلات الترجيح =================
@cmd(name="penalty", description="5 ركلات ترجيح ضد البوت")
@app_commands.guild_only()
async def penalty(i: discord.Interaction):
    goals, shots = [0], [0]
    view = GameView(i.user)

    async def shoot(it, button):
        keeper = random.choice(["شمال", "النص", "يمين"])
        shots[0] += 1
        scored = keeper != button.label
        goals[0] += scored
        text = f"{'⚽ جووول!' if scored else '🧤 اتصدت!'} ({goals[0]}/{shots[0]})"
        if shots[0] == 5:
            view.lock()
            text += "\n" + win(it, it.user, goals[0])
        await it.response.edit_message(content=text, view=view)

    for side in ("يمين", "النص", "شمال"):
        view.add(shoot, label=side)
    await i.response.send_message("🥅 اختار هتشوط فين:", view=view)


# ================= الكنز والقنابل =================
@cmd(name="treasure", description="افتح الصناديق وابعد عن القنبلة")
@app_commands.guild_only()
async def treasure(i: discord.Interaction):
    bombs = set(random.sample(range(12), 3))
    total, buttons = [0], []
    view = GameView(i.user)

    async def open_box(it, button):
        button.disabled = True
        if buttons.index(button) in bombs:
            button.emoji = "💣"
            view.lock()
            text = "💥 قنبلة! خسرت اللي جمعته"
        else:
            button.emoji = "💎"
            total[0] += 2
            text = f"معاك {total[0]} نقطة، تكمل ولا تسحب؟"
            if total[0] == 18:
                view.lock()
                text = win(it, it.user, total[0])
        await it.response.edit_message(content=text, view=view)

    async def cash(it, button):
        view.lock()
        await it.response.edit_message(content=win(it, it.user, total[0]), view=view)

    for n in range(12):
        buttons.append(view.add(open_box, label=str(n + 1), row=n // 4))
    view.add(cash, label="اسحب", style=discord.ButtonStyle.success, row=3)
    await i.response.send_message("🎁 فيه 3 قنابل في 12 صندوق", view=view)


# ================= افتكر الترتيب =================
@cmd(name="simon", description="احفظ ترتيب الألوان وكرره")
@app_commands.guild_only()
async def simon(i: discord.Interaction):
    colors = ["🔴", "🟢", "🔵", "🟡"]
    sequence, step, ready = [random.choice(colors) for _ in range(3)], [0], [False]
    view = GameView(i.user)

    async def show(it):
        ready[0] = False
        await it.edit_original_response(content=f"احفظ: {' '.join(sequence)}", view=view)
        await asyncio.sleep(1 + len(sequence) * 0.7)
        ready[0] = True
        await it.edit_original_response(content="كرر الترتيب 👇", view=view)

    async def press(it, button):
        if not ready[0]:
            return await it.response.defer()
        if str(button.emoji) != sequence[step[0]]:
            view.lock()
            score = len(sequence) - 3
            add_points(it.guild_id, it.user.id, score * 2)
            return await it.response.edit_message(
                content=f"❌ غلط! كسبت {score * 2} نقطة", view=view)
        step[0] += 1
        if step[0] < len(sequence):
            return await it.response.defer()
        step[0] = 0
        ready[0] = False
        sequence.append(random.choice(colors))
        await it.response.defer()
        await show(it)

    for color in colors:
        view.add(press, emoji=color)
    await i.response.send_message("استعد...", view=view)
    await show(i)


# ================= مبارزة =================
@cmd(name="duel", description="مبارزة ضد صاحبك")
@app_commands.guild_only()
async def duel(i: discord.Interaction, opponent: discord.Member):
    if not valid_opponent(i, opponent):
        return await i.response.send_message("اختار لاعب تاني.", ephemeral=True)
    players, hp, turn = [i.user, opponent], [100, 100], [0]
    view = GameView(*players)

    def status():
        return "\n".join(f"{p.mention} ❤️ {h}" for p, h in zip(players, hp))

    async def act(it, button):
        me = turn[0]
        if it.user.id != players[me].id:
            return await it.response.send_message("استنى دورك.", ephemeral=True)
        if button.label == "ضربة":
            hp[1 - me] -= random.randint(10, 22)
        elif button.label == "ضربة قوية":
            hp[1 - me] -= random.choice([0, 35])
        else:
            hp[me] = min(100, hp[me] + random.randint(8, 18))
        if hp[1 - me] <= 0:
            hp[1 - me] = 0
            view.lock()
            text = f"{status()}\n{win(it, it.user, 6)}"
        else:
            turn[0] = 1 - me
            text = f"{status()}\nدور {players[turn[0]].mention}"
        await it.response.edit_message(content=text, view=view)

    for label in ("ضربة", "ضربة قوية", "علاج"):
        view.add(act, label=label)
    await i.response.send_message(f"⚔️\n{status()}\nدور {i.user.mention}", view=view)


# ================= الترتيب والمساعدة =================
@cmd(name="top", description="أحسن 10 لاعبين")
@app_commands.guild_only()
async def top(i: discord.Interaction):
    ranking = sorted(scores.get(str(i.guild_id), {}).items(), key=lambda x: -x[1])[:10]
    text = "\n".join(f"**{n}.** <@{uid}> — {pts}" for n, (uid, pts) in enumerate(ranking, 1))
    await i.response.send_message(
        f"🏆 الترتيب\n{text or 'لسه مفيش نقاط'}", allowed_mentions=discord.AllowedMentions.none())


@cmd(name="help", description="كل الألعاب")
async def help_cmd(i: discord.Interaction):
    lines = [f"`/{c.name}` — {c.description}" for c in bot.tree.get_commands()]
    await i.response.send_message(("🎮 **الأوامر**\n" + "\n".join(lines))[:2000], ephemeral=True)


@bot.tree.error
async def on_error(i: discord.Interaction, error):
    if isinstance(error, app_commands.CommandOnCooldown):
        return await i.response.send_message(f"استنى {error.retry_after:.0f} ثانية ⏳", ephemeral=True)
    print("Error:", repr(error))


systems.register(bot.tree, scores, add_points, save_scores)
party.register(bot.tree, quiz, GameView, AnswerModal, normalize, add_points, scores, WORDS, build_card)


if __name__ == "__main__":
    token_file = BASE / "token.txt"
    token = (
        os.getenv("DISCORD_TOKEN")
        or (token_file.read_text(encoding="utf-8").strip() if token_file.exists() else "")
        or DEFAULT_TOKEN
    )
    if not token:
        raise SystemExit("حط التوكن في ملف token.txt جنب bot.py")
    bot.run(token)