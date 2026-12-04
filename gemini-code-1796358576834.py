"""ألعاب القائمة الإضافية: ألعاب سريعة + ألعاب جماعية بلوبي + نظام الفعاليات."""
import asyncio
import random
import time
from collections import Counter

import discord
from discord import app_commands

import systems

NAMES = ["truefalse", "who", "brand", "fast", "reverse", "spell", "missing", "sequence", "sort",
         "spy", "impostor", "mafia", "bomb", "chairs", "auction", "roulette", "hide",
         "wordle", "rpsvs", "event"]
systems.GROUP.update(NAMES)
QUIET = discord.AllowedMentions.none()


def register(tree, quiz, GameView, AnswerModal, normalize, add_points, scores, WORDS, build_card=None):
    cmd = tree.command
    busy = set()  # لعبة جماعية أو فعالية واحدة في كل روم

    def reward(guild, members, pts=None):
        cfg = systems.guild_data(guild.id)["config"]
        pts = pts if pts is not None else cfg.get("group_points", 10)
        lines = []
        for m in members:
            total = pts + systems.record_win(guild.id, m.id)
            add_points(guild.id, m.id, total)
            systems.schedule_roles(guild, m.id, scores.get(str(guild.id), {}))
            lines.append(f"🎉 {m.mention} كسب {total} نقطة")
        return "\n".join(lines)

    # ---------- ألعاب سريعة ----------
    TF = [("الشمس نجم", "صح"), ("الحوت من الأسماك", "غلط"), ("الماء بيغلي عند 100 درجة عند سطح البحر", "صح"),
          ("القاهرة على البحر الأحمر", "غلط"), ("العنكبوت له 8 أرجل", "صح"), ("القمر بينور من نفسه", "غلط"),
          ("الذهب معدنه أثقل من الفضة", "صح"), ("أصغر قارة في العالم هي أستراليا", "صح")]
    WHO = [("عالم صاغ قوانين الحركة والجاذبية", "نيوتن", ["أينشتاين", "جاليليو", "داروين"]),
           ("رحالة مغربي مشهور لف العالم الإسلامي", "ابن بطوطة", ["ابن خلدون", "ابن سينا", "الإدريسي"]),
           ("أديب مصري أخد نوبل في الأدب", "نجيب محفوظ", ["طه حسين", "توفيق الحكيم", "العقاد"]),
           ("مخترع المصباح الكهربائي العملي", "إديسون", ["تسلا", "ماركوني", "فاراداي"])]
    BRANDS = [("شركة بتعمل آيفون", "Apple", ["Samsung", "Nokia", "Sony"]),
              ("شركة صاحبة محرك بحث وأندرويد", "Google", ["Microsoft", "Meta", "Amazon"]),
              ("شركة ألعاب صاحبة Mario", "Nintendo", ["Sega", "Sony", "Ubisoft"]),
              ("منصة تطوير الأكواد الأشهر", "GitHub", ["GitLab", "Bitbucket", "Heroku"])]
    SENTENCES = ["مين ما جدش ما وجدش", "في التأني السلامة وفي العجلة الندامة",
                 "الصبر مفتاح الفرج", "العلم في الصغر كالنقش على الحجر",
                 "اطلب العلم من المهد إلى اللحد"]
    PROVERBS = [("الصبر مفتاح ___", "الفرج", ["الباب", "النجاح", "الرزق"]),
                ("اللي فات ___", "مات", ["راح", "عدى", "نام"]),
                ("الجار قبل ___", "الدار", ["الأهل", "الطريق", "السفر"]),
                ("رب ضارة ___", "نافعة", ["مفيدة", "قريبة", "سريعة"])]

    @cmd(name="truefalse", description="صح أم خطأ")
    @app_commands.guild_only()
    async def truefalse(i: discord.Interaction):
        q, a = random.choice(TF)
        await quiz(i, f"❓ {q}", a, ["صح", "غلط"], 2)

    def bank(name, description, title, table):
        async def run(i: discord.Interaction):
            q, a, others = random.choice(table)
            await quiz(i, f"{title} {q}", a, [a, *others], 3)
        tree.command(name=name, description=description)(app_commands.guild_only()(run))

    bank("who", "من هو؟", "🕵️ مين هو:", WHO)
    bank("brand", "خمن الشركة", "🏷️", BRANDS)
    bank("missing", "الكلمة المفقودة", "🧩", PROVERBS)

    async def typed(i, prompt, answer, pts):
        """أول واحد يكتب الإجابة الصح من النافذة يكسب."""
        seconds = systems.guild_data(i.guild_id)["config"]["answer_time"]
        view = GameView(timeout=seconds)
        start = time.monotonic()
        clean = lambda t: " ".join(normalize(t).split())

        async def submit(it, value):
            if view.is_finished():
                return await it.response.send_message("خلصت.", ephemeral=True)
            if clean(value) != clean(answer):
                return await it.response.send_message("غلط ❌", ephemeral=True)
            view.lock()
            elapsed = time.monotonic() - start
            systems.record_time(it.guild_id, it.user.id, elapsed)
            await it.response.edit_message(
                content=f"{prompt}\n✅ {answer} ⚡ {elapsed:.2f}ث\n{reward(it.guild, [it.user], pts)}", view=view)

        async def ask(it, button):
            modal = AnswerModal("إجابتك", "اكتب هنا", submit)
            modal.answer.max_length = 100
            await it.response.send_modal(modal)

        view.add(ask, label="جاوب", style=discord.ButtonStyle.primary)
        card = build_card("تحدي السرعة", prompt, f"الوقت: {seconds} ثانية") if build_card else None
        if card:
            await i.response.send_message(content=f"⏱️ {seconds} ثانية", file=card, view=view)
        else:
            await i.response.send_message(f"{prompt}\n⏱️ {seconds} ثانية", view=view)
        if await view.wait():
            view.lock()
            await i.edit_original_response(content=f"{prompt}\n⌛ الإجابة: {answer}", view=view)

    @cmd(name="fast", description="الأسرع في الكتابة")
    @app_commands.guild_only()
    async def fast(i: discord.Interaction):
        s = random.choice(SENTENCES)
        shown = " ".join("‌".join(w) if len(w) < 2 else w[0] + "͏" + w[1:] for w in s.split())
        await typed(i, f"⌨️ اكتب: {shown}", s, 4)

    @cmd(name="reverse", description="الكلمة المعكوسة")
    @app_commands.guild_only()
    async def reverse(i: discord.Interaction):
        w = random.choice(WORDS)
        await typed(i, f"🔁 رجّع الكلمة لأصلها: {' '.join(w[::-1])}", w, 3)

    @cmd(name="spell", description="فكك الكلمة")
    @app_commands.guild_only()
    async def spell(i: discord.Interaction):
        w = random.choice(WORDS)
        await typed(i, f"✂️ فكك الكلمة بمسافة بين كل حرف: {w}", " ".join(w), 3)

    @cmd(name="sequence", description="المتتالية")
    @app_commands.guild_only()
    async def sequence(i: discord.Interaction):
        start, step = random.randint(1, 20), random.randint(2, 9)
        shown = "، ".join(str(start + step * n) for n in range(4))
        await typed(i, f"🔢 الرقم اللي بعده: {shown}", str(start + step * 4), 3)

    @cmd(name="sort", description="رتب الأرقام من الأصغر للأكبر")
    @app_commands.guild_only()
    async def sort(i: discord.Interaction):
        nums = random.sample(range(1, 100), 5)
        await typed(i, f"📶 رتب من الأصغر (بمسافات): {' - '.join(map(str, nums))}",
                    " ".join(map(str, sorted(nums))), 4)

    # ---------- أدوات الألعاب الجماعية ----------
    async def lobby(i, title, minimum):
        if i.channel_id in busy:
            await i.response.send_message("فيه لعبة شغالة هنا.", ephemeral=True)
            return None
        busy.add(i.channel_id)
        seconds = systems.guild_data(i.guild_id)["config"].get("lobby_time", 30)
        view = GameView(timeout=seconds)
        joined = {i.user.id: i.user}

        async def join(it, button):
            if len(joined) >= 20 and it.user.id not in joined:
                return await it.response.send_message("اللوبي مليان.", ephemeral=True)
            joined[it.user.id] = it.user
            await it.response.send_message("دخلت ✅", ephemeral=True)

        view.add(join, label="انضم", style=discord.ButtonStyle.success)
        await i.response.send_message(
            f"🎮 {title}: اضغط انضم خلال {seconds} ثانية (أقل عدد {minimum})", view=view)
        await view.wait()
        view.lock()
        if len(joined) < minimum:
            busy.discard(i.channel_id)
            await i.channel.send("العدد مش كفاية، اتلغت.")
            return None
        return list(joined.values())

    async def choose(channel, text, choices, seconds=30):
        """choices = {لاعب: [اختيارات]}. كل لاعب يختار في السر. ترجع {id: الاختيار}."""
        by_id = {p.id: opts for p, opts in choices.items()}
        if not by_id:
            return {}
        picked = {}
        view = GameView(timeout=seconds)

        async def open_menu(it, button):
            if it.user.id not in by_id:
                return await it.response.send_message("مش دورك.", ephemeral=True)
            if it.user.id in picked:
                return await it.response.send_message("اخترت بالفعل ✅", ephemeral=True)
            menu = GameView(it.user, timeout=seconds)
            for option in by_id[it.user.id][:20]:
                async def pick(x, b, option=option):
                    if view.is_finished():
                        return await x.response.send_message("الوقت خلص.", ephemeral=True)
                    picked[x.user.id] = option
                    menu.lock()
                    await x.response.edit_message(content="تم ✅", view=menu)
                    if len(picked) == len(by_id):
                        view.stop()
                menu.add(pick, label=str(getattr(option, "display_name", option))[:80])
            await it.response.send_message("اختار:", view=menu, ephemeral=True)

        view.add(open_menu, label="اختار", style=discord.ButtonStyle.primary)
        message = await channel.send(f"{text} ({seconds} ثانية)", view=view, allowed_mentions=QUIET)
        await view.wait()
        view.lock()
        await message.edit(view=view)
        return picked

    async def secrets(channel, text, info):
        view = GameView(timeout=300)

        async def show(it, button):
            await it.response.send_message(info.get(it.user.id, "انت مش في اللعبة."), ephemeral=True)

        view.add(show, label="شوف دورك 🤫")
        await channel.send(text, view=view)

    def top_vote(votes):
        count = Counter(votes.values()).most_common(2)
        if not count or (len(count) > 1 and count[0][1] == count[1][1]):
            return None
        return count[0][0]

    def others(players, me):
        return [p for p in players if p != me]

    def group(name, description, title, minimum):
        def decorate(play):
            async def run(i: discord.Interaction):
                players = await lobby(i, title, minimum)
                if not players:
                    return
                try:
                    await play(i.channel, i.guild, players)
                finally:
                    busy.discard(i.channel_id)
            tree.command(name=name, description=description)(app_commands.guild_only()(run))
            return play
        return decorate

    # ---------- الجاسوس والمحتال ----------
    PLACES = ["المطار", "المستشفى", "المدرسة", "المطعم", "البحر", "السينما", "الملعب", "المكتبة"]
    PAIRS = [("شاي", "قهوة"), ("قطة", "كلب"), ("بحر", "نهر"), ("قطار", "مترو"), ("تفاح", "كمثرى")]

    async def hidden_role(channel, guild, players, info, odd, label):
        await secrets(channel, "كل واحد يشوف كلمته، وبعدين اتناقشوا 90 ثانية.", info)
        await asyncio.sleep(90)
        votes = await choose(channel, f"🗳️ مين {label}؟", {p: others(players, p) for p in players})
        if top_vote(votes) == odd:
            winners, text = others(players, odd), f"اتكشف! {label} كان {odd.mention}"
        else:
            winners, text = [odd], f"{label} {odd.mention} هرب!"
        await channel.send(f"{text}\n{reward(guild, winners)}")

    @group("spy", "الجاسوس", "الجاسوس", 3)
    async def spy(channel, guild, players):
        odd, place = random.choice(players), random.choice(PLACES)
        info = {p.id: "انت الجاسوس 🕵️ حاول تعرف المكان" if p == odd else f"المكان: {place}" for p in players}
        await hidden_role(channel, guild, players, info, odd, "الجاسوس")

    @group("impostor", "المحتال: واحد كلمته مختلفة", "المحتال", 3)
    async def impostor(channel, guild, players):
        odd, pair = random.choice(players), random.sample(random.choice(PAIRS), 2)
        info = {p.id: f"كلمتك: {pair[p == odd]}" for p in players}
        await hidden_role(channel, guild, players, info, odd, "المحتال")

    # ---------- المافيا ----------
    @group("mafia", "المافيا", "المافيا", 4)
    async def mafia(channel, guild, players):
        order = random.sample(players, len(players))
        bad = set(order[:max(1, len(players) // 4)])
        doctor = order[len(bad)]
        info = {p.id: "انت مافيا 🔪 زمايلك: " + ", ".join(b.display_name for b in bad) if p in bad
                else "انت الدكتور 💉" if p == doctor else "انت مواطن 👤" for p in players}
        await secrets(channel, "🌙 شوفوا أدواركم.", info)
        alive = list(players)
        for _ in range(12):
            night = {p: [x for x in alive if x not in bad] for p in alive if p in bad}
            if doctor in alive:
                night[doctor] = list(alive)
            picks = await choose(channel, "🌙 الليل: المافيا والدكتور يختاروا", night)
            target = top_vote({k: v for k, v in picks.items() if doctor is None or k != doctor.id})
            if target and target in alive and target != picks.get(doctor.id):
                alive.remove(target)
                await channel.send(f"☀️ {target.mention} اتقتل.")
            else:
                await channel.send("☀️ محدش مات.")
            if sum(p in bad for p in alive) * 2 >= len(alive):
                break
            await asyncio.sleep(45)
            votes = await choose(channel, "🗳️ اتهموا مين؟", {p: others(alive, p) for p in alive}, 45)
            out = top_vote(votes)
            if out and out in alive:
                alive.remove(out)
                await channel.send(f"{out.mention} خرج وكان {'مافيا 🔪' if out in bad else 'بريء'}")
            else:
                await channel.send("محدش خرج.")
            mafia_left = sum(p in bad for p in alive)
            if not mafia_left or mafia_left * 2 >= len(alive):
                break
        town_won = not any(p in bad for p in alive)
        winners = [p for p in players if (p not in bad) == town_won]
        await channel.send(f"{'المواطنين' if town_won else 'المافيا'} كسبوا!\n{reward(guild, winners)}")

    # ---------- القنبلة ----------
    @group("bomb", "القنبلة الموقوتة", "القنبلة", 2)
    async def bomb(channel, guild, players):
        alive = list(players)
        while len(alive) > 1:
            holder = [random.choice(alive)]
            view = GameView(*alive, timeout=None)

            async def throw(it, button):
                if it.user != holder[0]:
                    return await it.response.send_message("القنبلة مش معاك.", ephemeral=True)
                holder[0] = random.choice(others(alive, it.user))
                await it.response.edit_message(content=f"💣 مع {holder[0].mention}", view=view)

            view.add(throw, label="ارميها!", style=discord.ButtonStyle.danger)
            message = await channel.send(f"💣 مع {holder[0].mention}", view=view)
            await asyncio.sleep(random.uniform(6, 20))
            view.lock()
            alive.remove(holder[0])
            await message.edit(content=f"💥 انفجرت في {holder[0].mention}", view=view)
        await channel.send(reward(guild, alive))

    # ---------- الكرسي الموسيقي ----------
    @group("chairs", "الكرسي الموسيقي", "الكرسي الموسيقي", 2)
    async def chairs(channel, guild, players):
        alive = list(players)
        while len(alive) > 1:
            await channel.send("🎵 المزيكا شغالة... استنوا")
            await asyncio.sleep(random.uniform(3, 8))
            seats, seated = len(alive) - 1, []
            view = GameView(*alive, timeout=15)

            async def sit(it, button):
                if len(seated) < seats and it.user not in seated:
                    seated.append(it.user)
                    await it.response.send_message("قعدت 🪑", ephemeral=True)
                else:
                    await it.response.send_message("مفيش مكان ليك.", ephemeral=True)
                if len(seated) >= seats:
                    view.stop()

            view.add(sit, label="اقعد 🪑", style=discord.ButtonStyle.success)
            message = await channel.send(f"⏹️ اقعدوا! الكراسي: {seats}", view=view)
            await view.wait()
            view.lock()
            await message.edit(view=view)
            if not seated:
                await channel.send("محدش قعد، اللعبة اتلغت.")
                return
            alive = seated
            await channel.send("فاضل: " + " ".join(p.mention for p in alive))
        await channel.send(reward(guild, alive))

    # ---------- مزاد الصناديق ----------
    @group("auction", "مزاد الصناديق", "مزاد الصناديق", 2)
    async def auction(channel, guild, players):
        coins = {p.id: 100 for p in players}
        loot = {p.id: 0 for p in players}
        for n in range(1, 4):
            picks = await choose(channel, f"📦 صندوق {n}/3: زايد في السر (معاك 100 عملة للعبة كلها)",
                                 {p: [b for b in (0, 10, 25, 50, 75, 100) if b <= coins[p.id]] for p in players})
            best = max(picks.values(), default=0)
            if not best:
                await channel.send("محدش زايد.")
                continue
            buyer = random.choice([p for p in players if picks.get(p.id) == best])
            value = random.randint(0, 100)
            coins[buyer.id] -= best
            loot[buyer.id] += value
            await channel.send(f"{buyer.mention} اشتراه بـ {best} وطلع فيه {value} 💰")
        total = {p: coins[p.id] + loot[p.id] for p in players}
        high = max(total.values())
        await channel.send(reward(guild, [p for p in players if total[p] == high]))

    # ---------- الروليت (إقصاء) ----------
    @group("roulette", "روليت الإقصاء", "الروليت", 3)
    async def roulette(channel, guild, players):
        alive = list(players)
        while len(alive) > 1:
            chooser = random.choice(alive)
            picks = await choose(channel, f"🎡 العجلة وقفت على {chooser.mention}، يطرد مين؟",
                                 {chooser: others(alive, chooser)}, 20)
            out = picks.get(chooser.id) or random.choice(others(alive, chooser))
            alive.remove(out)
            await channel.send(f"❌ {out.mention} خرج")
        await channel.send(reward(guild, alive))

    # ---------- الاختباء ----------
    @group("hide", "الاختباء", "الاختباء", 3)
    async def hide(channel, guild, players):
        seeker = random.choice(players)
        spots = ["السرير", "الدولاب", "المطبخ", "الستارة", "البلكونة"]
        hiders = others(players, seeker)
        where = await choose(channel, f"🙈 استخبوا! (اللي بيدور: {seeker.mention})", {p: spots for p in hiders})
        where = {p.id: where.get(p.id) or random.choice(spots) for p in hiders}
        for turn in range(2):
            picks = await choose(channel, f"🔦 دور {turn + 1}/2: {seeker.mention} هيدور فين؟", {seeker: spots})
            spot = picks.get(seeker.id)
            found = [p for p in hiders if where[p.id] == spot]
            hiders = [p for p in hiders if p not in found]
            await channel.send("لقى: " + (" ".join(p.mention for p in found) or "محدش"))
            if not hiders:
                break
        await channel.send(reward(guild, hiders or [seeker]))

    # ---------- وودل (كلمات 5 أحرف صحيحة) ----------
    FIVE = ["مدرسة", "زرافة", "مفتاح", "سفينة", "مكتبة", "صحراء", "فراشة", "نظارة", "قلمون", "حديقة"]

    def marks(guess, word):
        result, left = ["⬛"] * 5, Counter(w for g, w in zip(guess, word) if g != w)
        for n, (g, w) in enumerate(zip(guess, word)):
            if g == w:
                result[n] = "🟩"
            elif left[g]:
                result[n], left[g] = "🟨", left[g] - 1
        return "".join(result)

    @cmd(name="wordle", description="وودل: خمن كلمة من 5 حروف")
    @app_commands.guild_only()
    async def wordle(i: discord.Interaction):
        word, rows = random.choice(FIVE), []
        view = GameView(timeout=300)

        async def submit(it, value):
            if view.is_finished() or len(value) != 5:
                return await it.response.send_message("اكتب 5 حروف.", ephemeral=True)
            guess, target = normalize(value), normalize(word)
            rows.append(f"{marks(guess, target)}  {value}")
            text = "\n".join(rows) + "\n(الترتيب من اليمين للحروف: أول مربع = أول حرف)"
            if guess == target:
                view.lock()
                text += "\n" + reward(it.guild, [it.user], 10)
            elif len(rows) == 6:
                view.lock()
                text += f"\nالكلمة: {word}"
            await it.response.edit_message(content=text, view=view)

        async def ask(it, button):
            await it.response.send_modal(AnswerModal("وودل", "كلمة من 5 حروف", submit))

        view.add(ask, label="خمن", style=discord.ButtonStyle.primary)
        await i.response.send_message("🟩 خمنوا كلمة من 5 حروف، معاكم 6 محاولات", view=view)

    # ---------- حجر ورقة مقص بين لاعبين ----------
    @group("rpsvs", "حجر ورقة مقص بين اللاعبين", "حجر ورقة مقص", 2)
    async def rpsvs(channel, guild, players):
        pair = players[:2]
        picks = await choose(channel, f"{pair[0].mention} ضد {pair[1].mention}",
                             {p: ["حجر", "ورقة", "مقص"] for p in pair})
        a, b = (picks.get(p.id) for p in pair)
        beats = {"حجر": "مقص", "ورقة": "حجر", "مقص": "ورقة"}
        if a == b:
            return await channel.send(f"تعادل 🤝 ({a or 'محدش اختار'})")
        winner = pair[0] if a and (not b or beats[a] == b) else pair[1]
        await channel.send(f"{a or '-'} ضد {b or '-'}\n{reward(guild, [winner])}")

    # ---------- نظام الفعاليات المتتالية ----------
    @cmd(name="event", description="تشغيل فعالية عدة جولات متتالية من أسئلة/ألعاب")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30)
    async def event_cmd(i: discord.Interaction, rounds: app_commands.Range[int, 2, 10] = 5):
        if i.channel_id in busy:
            return await i.response.send_message("فيه لعبة أو فعالية شغالة هنا.", ephemeral=True)
        busy.add(i.channel_id)
        event_scores = Counter()
        seconds = systems.guild_data(i.guild_id)["config"]["answer_time"]

        await i.response.send_message(f"🎉 بدأت الفعالية! عدد الجولات: **{rounds}**")
        try:
            for r in range(1, rounds + 1):
                q, ans, others = random.choice(WHO + BRANDS + PROVERBS)
                view = GameView(timeout=seconds)
                tried = set()
                winner_holder = [None]

                async def pick(it, button):
                    if view.is_finished():
                        return await it.response.send_message("الجولة خلصت.", ephemeral=True)
                    if it.user.id in tried:
                        return await it.response.send_message("ليك محاولة واحدة في الجولة.", ephemeral=True)
                    tried.add(it.user.id)
                    if button.label != ans:
                        return await it.response.send_message("غلط ❌", ephemeral=True)
                    winner_holder[0] = it.user
                    view.lock()
                    await it.response.edit_message(
                        content=f"جولة {r}/{rounds} — {q}\n✅ **{ans}** — فاز {it.user.mention}!", view=view)

                for opt in random.sample([ans, *others], len([ans, *others])):
                    view.add(pick, label=opt, style=discord.ButtonStyle.primary)

                msg = await i.channel.send(f"**جولة {r}/{rounds}:** {q} ⏱️ {seconds}ث", view=view)
                await view.wait()
                if not winner_holder[0]:
                    view.lock()
                    await msg.edit(content=f"جولة {r}/{rounds} — {q}\n⌛ انتهى الوقت! الإجابة: **{ans}**", view=view)
                else:
                    event_scores[winner_holder[0].id] += 1
                if r < rounds:
                    await asyncio.sleep(2)

            if not event_scores:
                await i.channel.send("🏁 انتهت الفعالية بدون فائزين.")
                return

            top_pts = max(event_scores.values())
            champions = [i.guild.get_member(uid) for uid, pts in event_scores.items() if pts == top_pts]
            champions = [m for m in champions if m]
            board = "\n".join(f"**{idx}.** <@{uid}> — {pts} جولة"
                              for idx, (uid, pts) in enumerate(event_scores.most_common(5), 1))
            await i.channel.send(
                f"🏁 **نتائج الفعالية:**\n{board}\n\n{reward(i.guild, champions, 15)}",
                allowed_mentions=QUIET)
        finally:
            busy.discard(i.channel_id)

    @cmd(name="lobbyset", description="وقت التسجيل ونقاط الفوز الجماعي (للإدارة)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def lobbyset(i: discord.Interaction, seconds: app_commands.Range[int, 10, 120],
                       points: app_commands.Range[int, 1, 1000]):
        systems.guild_data(i.guild_id)["config"].update(lobby_time=seconds, group_points=points)
        systems.save()
        await i.response.send_message("تم ✅", ephemeral=True)