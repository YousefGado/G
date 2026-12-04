"""الأنظمة: السلاسل، الرتب التلقائية، الصلاحيات، الإعدادات، الإحصائيات، إدارة النقاط."""
import asyncio
import json
import os
from collections import Counter
from datetime import date
from pathlib import Path

import discord
from discord import app_commands

DATA_FILE = Path(__file__).parent / "data.json"
SOLO = {"rps", "xo", "guess", "hangman", "blackjack", "memory", "sticks", "penalty", "treasure"}
GROUP = {"trivia", "emoji", "math", "scramble", "reaction", "flags", "capitals", "riddle",
         "odd", "connect4", "duel", "event"}
INSTANT = {"dice", "coin", "8ball", "slots", "mines", "highlow", "simon"}
GAMES = SOLO | GROUP | INSTANT

try:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
except (FileNotFoundError, json.JSONDecodeError):
    data = {}
_tasks = set()


def save():
    temp = DATA_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, DATA_FILE)


def guild_data(guild_id):
    return data.setdefault(str(guild_id), {
        "config": {"room": None, "allow_role": None, "deny_role": None, "banned": [],
                   "answer_time": 30, "streak_every": 3, "streak_bonus": 5,
                   "milestones": {}, "top_role": None, "top_holder": None,
                   "lobby_time": 30, "group_points": 10},
        "players": {}, "days": {}, "games": {}, "rounds": 0, "won": 0})


def player(guild_id, user_id):
    return guild_data(guild_id)["players"].setdefault(str(user_id), {
        "streak": 0, "best": 0, "pending": False, "played": 0, "times": []})


def check(guild_id, channel_id, user_id, role_ids, game):
    """ترجع سبب المنع، أو None لو مسموح."""
    cfg = guild_data(guild_id)["config"]
    if user_id in cfg["banned"]:
        return "انت ممنوع من الألعاب."
    if cfg["room"] and channel_id != cfg["room"]:
        return f"الألعاب في <#{cfg['room']}> بس."
    if cfg["deny_role"] in role_ids:
        return "رتبتك ممنوعة من الألعاب."
    if cfg["allow_role"] and cfg["allow_role"] not in role_ids:
        return "الألعاب لرتبة معينة بس."
    return None


def record_start(guild_id, user_id, game):
    g, p = guild_data(guild_id), player(guild_id, user_id)
    if game in SOLO:
        if p["pending"]:
            p["streak"] = 0
        p["pending"] = True
    p["played"] += 1
    g["rounds"] += 1
    today = date.today().isoformat()
    g["days"][today] = g["days"].get(today, 0) + 1
    g["games"][game] = g["games"].get(game, 0) + 1
    save()


def record_win(guild_id, user_id):
    """تحدث السلسلة وترجع نقاط المكافأة."""
    g, p = guild_data(guild_id), player(guild_id, user_id)
    g["won"] += 1
    p["pending"] = False
    p["streak"] += 1
    p["best"] = max(p["best"], p["streak"])
    every = g["config"]["streak_every"]
    save()
    return g["config"]["streak_bonus"] if every and p["streak"] % every == 0 else 0


def record_time(guild_id, user_id, seconds):
    p = player(guild_id, user_id)
    p["times"] = (p["times"] + [round(seconds, 2)])[-50:]
    save()


async def _safe_member(guild: discord.Guild, user_id: int):
    member = guild.get_member(user_id)
    if member:
        return member
    try:
        return await guild.fetch_member(user_id)
    except discord.HTTPException:
        return None


async def update_roles(guild, user_id, scores):
    if not guild:
        return
    g = guild_data(guild.id)
    cfg = g["config"]
    guild_scores = scores.get(str(guild.id), {})
    mine = guild_scores.get(str(user_id), 0)
    try:
        member = await _safe_member(guild, user_id)
        if member:
            for points, role_id in cfg["milestones"].items():
                role = guild.get_role(int(role_id))
                if role and mine >= int(points) and role not in member.roles:
                    await member.add_roles(role, reason="نقاط الألعاب")

        role = guild.get_role(cfg["top_role"] or 0)
        if role and guild_scores:
            leader = int(max(guild_scores, key=guild_scores.get))
            old = cfg["top_holder"]
            if old and old != leader:
                old_member = await _safe_member(guild, old)
                if old_member and role in old_member.roles:
                    await old_member.remove_roles(role, reason="فقدان صدارة الألعاب")
            leader_member = await _safe_member(guild, leader)
            if leader_member and role not in leader_member.roles:
                await leader_member.add_roles(role, reason="المتصدر الأول في الألعاب")
            cfg["top_holder"] = leader
            save()
    except discord.HTTPException as e:
        print("تعذر تعديل الرتب (راجع صلاحية Manage Roles وترتيب رتبة البوت):", e)


def schedule_roles(guild, user_id, scores):
    task = asyncio.create_task(update_roles(guild, user_id, scores))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


# ================= أوامر الإدارة =================
def register(tree, scores, add_points, save_scores):
    admin = app_commands.Group(
        name="admin", description="إعدادات الألعاب (للإدارة)", guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True))

    async def done(i, text="تم ✅"):
        save()
        await i.response.send_message(text, ephemeral=True)

    @admin.command(name="room", description="روم الألعاب (سيبها فاضية للإلغاء)")
    async def room(i: discord.Interaction, channel: discord.TextChannel = None):
        guild_data(i.guild_id)["config"]["room"] = channel.id if channel else None
        await done(i)

    @admin.command(name="roles", description="رتبة مسموحة ورتبة ممنوعة (الفاضي يتلغي)")
    async def roles(i: discord.Interaction, allow: discord.Role = None, deny: discord.Role = None):
        cfg = guild_data(i.guild_id)["config"]
        cfg["allow_role"] = allow.id if allow else None
        cfg["deny_role"] = deny.id if deny else None
        await done(i)

    @admin.command(name="ban", description="امنع أو اسمح لعضو")
    async def ban(i: discord.Interaction, member: discord.Member, banned: bool):
        ids = set(guild_data(i.guild_id)["config"]["banned"])
        (ids.add if banned else ids.discard)(member.id)
        guild_data(i.guild_id)["config"]["banned"] = list(ids)
        await done(i)

    @admin.command(name="time", description="وقت الإجابة بالثواني")
    async def answer_time(i: discord.Interaction, seconds: app_commands.Range[int, 5, 120]):
        guild_data(i.guild_id)["config"]["answer_time"] = seconds
        await done(i)

    @admin.command(name="streak", description="مكافأة كل كام فوز متتالي (0 يلغيها)")
    async def streak(i: discord.Interaction, every: app_commands.Range[int, 0, 100],
                     bonus: app_commands.Range[int, 0, 1000]):
        cfg = guild_data(i.guild_id)["config"]
        cfg["streak_every"], cfg["streak_bonus"] = every, bonus
        await done(i)

    @admin.command(name="milestone", description="رتبة تتاخد عند عدد نقاط")
    async def milestone(i: discord.Interaction, points: app_commands.Range[int, 1, 1000000],
                        role: discord.Role):
        guild_data(i.guild_id)["config"]["milestones"][str(points)] = role.id
        await done(i)

    @admin.command(name="toprole", description="رتبة المتصدر رقم 1")
    async def toprole(i: discord.Interaction, role: discord.Role):
        guild_data(i.guild_id)["config"]["top_role"] = role.id
        await done(i)

    @admin.command(name="points", description="ضيف أو اخصم نقاط (بالسالب للخصم)")
    async def points(i: discord.Interaction, member: discord.Member, amount: int):
        add_points(i.guild_id, member.id, amount)
        schedule_roles(i.guild, member.id, scores.get(str(i.guild_id), {}))
        await done(i)

    @admin.command(name="reset", description="صفر نقاط عضو، أو الكل")
    async def reset(i: discord.Interaction, member: discord.Member = None, everyone: bool = False):
        if not member and not everyone:
            return await done(i, "اختار عضو، أو خلي everyone = True")
        board = scores.setdefault(str(i.guild_id), {})
        if everyone:
            board.clear()
        else:
            board.pop(str(member.id), None)
        save_scores()
        await done(i)

    tree.add_command(admin)

    @tree.command(name="stats", description="إحصائيات الألعاب")
    @app_commands.guild_only()
    async def stats(i: discord.Interaction):
        g = guild_data(i.guild_id)
        players = g["players"]
        favorite = Counter(g["games"]).most_common(3)
        active = sorted(players.items(), key=lambda x: -x[1]["played"])[:3]
        mine = player(i.guild_id, i.user.id)
        times = mine["times"]
        speed = f"أسرع {min(times):.2f}ث | متوسط {sum(times) / len(times):.2f}ث" if times else "-"
        ratio = min(100, 100 * g["won"] / g["rounds"]) if g["rounds"] else 0
        pts = scores.get(str(i.guild_id), {}).get(str(i.user.id), 0)
        await i.response.send_message(
            f"📊 جولات النهارده: {g['days'].get(date.today().isoformat(), 0)}\n"
            f"إجمالي الجولات: {g['rounds']} | نسبة اللي انتهت بفايز: {ratio:.0f}%\n"
            f"أكثر الألعاب: {', '.join(f'{n} ({c})' for n, c in favorite) or '-'}\n"
            f"أنشط اللاعبين: {', '.join(f'<@{u}>' for u, _ in active) or '-'}\n"
            f"أطول سلسلة: {max((p['best'] for p in players.values()), default=0)}\n"
            f"نقاطك: {pts} | سلسلتك: {mine['streak']} | سرعتك: {speed}",
            allowed_mentions=discord.AllowedMentions.none())