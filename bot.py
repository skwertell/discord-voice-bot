import discord
from discord.ext import commands, tasks
import asyncio
import sqlite3

intents = discord.Intents.default()
intents.members = True
intents.voice_states = True
intents.guilds = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# Database Setup
def init_db():
    conn = sqlite3.connect("voice_levels.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            xp REAL DEFAULT 0.0,
            level INTEGER DEFAULT 1
        )
    """)
    conn.commit()
    conn.close()

# Your specified milestone levels
ANNOUNCE_LEVELS = {
    0, 1, 3, 5, 10, 15, 20, 30, 40, 50, 60, 70, 80, 90, 100, 
    110, 130, 150, 160, 170, 180, 190, 200, 210, 230, 
    250, 260, 270, 280, 290, 300
}

# Corresponding rank names for each milestone level
RANK_NAMES = {
    0: "Level 0:Newcomer",
    1: "Level 1:Trainee",
    3: "Level 3:Novice",
    5: "Level 5:Apprentice",
    10: "Level 10:Initiate",
    15: "Level 15:Private",
    20: "Level 20:Corporal",
    30: "Level 30:Sergeant",
    40: "Level 40:Staff Sergeant",
    50: "Level 50:Veteran",
    60: "Level 60:Lieutenant",
    70: "Level 70:Captain",
    80: "Level 80:Major",
    90: "Level 90:Colonel",
    100: "Level 100:Commander",
    110: "Level 110:Elite",
    130: "Level 130:Hero",
    150: "Level 150:Champion",
    160: "Level 160:Master",
    170: "Level 170:Grandmaster",
    180: "Level 180:Legend",
    190: "Level 190:Mythic",
    200: "Level 200:Warlord",
    210: "Level 210:Overlord",
    230: "Level 230:Ascendant",
    250: "Level 250:Immortal",
    260: "Level 260:Celestial",
    270: "Level 270:Ethereal",
    280: "Level 280:Divine",
    290: "Level 290:Transcendent",
    300: "Level 300:Deity"
}

def calculate_xp_for_level(level):
    """Formula: Base XP required to reach the next level."""
    return level * 150

@bot.event
async def on_ready():
    init_db()
    print(f"Logged in as {bot.user.name} (ID: {bot.user.id})")
    print("Persistent SQLite Voice XP tracking is active!")
    track_voice_xp.start()

@tasks.loop(seconds=60)
async def track_voice_xp():
    """Awards XP based on mute/deafen status every 60 seconds and saves to SQLite (Archangels only)."""
    conn = sqlite3.connect("voice_levels.db")
    cursor = conn.cursor()

    for guild in bot.guilds:
        for vc in guild.voice_channels:
            # Filter out bots and ensure members have the "Archangels" role
            valid_members = [
                m for m in vc.members 
                if not m.bot and discord.utils.get(m.roles, name="Archangels") is not None
            ]
            if len(vc.members) < 2:  # Keep base channel requirement check or update as needed
                # Note: To keep the original requirement that the channel needs at least 2 valid members:
                pass 

            # Let's properly filter valid members where room has at least 2 total valid people
            actual_valid_members = [
                m for m in vc.members 
                if not m.bot and discord.utils.get(m.roles, name="Archangels") is not None
            ]
            
            # If the room doesn't have at least 2 Archangels, skip XP for everyone in this channel
            if len(actual_valid_members) < 2:
                continue  

            for member in actual_valid_members:
                cursor.execute("INSERT OR IGNORE INTO users (user_id, xp, level) VALUES (?, 0.0, 1)", (member.id,))
                
                is_deaf = member.voice.self_deaf or member.voice.deaf
                is_mute = member.voice.self_mute or member.voice.mute

                if is_deaf:
                    xp_gained = 0.2
                elif is_mute:
                    xp_gained = 0.3
                else:
                    xp_gained = 0.5

                cursor.execute("UPDATE users SET xp = xp + ? WHERE user_id = ?", (xp_gained, member.id))
                conn.commit()

                # Fetch updated data
                cursor.execute("SELECT xp, level FROM users WHERE user_id = ?", (member.id,))
                user_xp, current_level = cursor.fetchone()

                # Check level-ups (using a while loop to catch multiple level jumps)
                while current_level < 300:
                    required_xp = calculate_xp_for_level(current_level)
                    if user_xp >= required_xp:
                        current_level += 1
                        cursor.execute("UPDATE users SET level = ? WHERE user_id = ?", (current_level, member.id))
                        conn.commit()

                        # Check if this new level is a milestone
                        if current_level in ANNOUNCE_LEVELS:
                            bot.loop.create_task(handle_milestone_reward(member, guild, current_level))
                    else:
                        break

    conn.close()

async def handle_milestone_reward(member, guild, level):
    rank_name = RANK_NAMES.get(level, f"Level {level} Rank")
    
    try:
        # Manage Discord Roles automatically
        role = discord.utils.get(guild.roles, name=rank_name)
        if not role:
            role = await guild.create_role(name=rank_name, reason="Voice Leveling System Milestones")

        # Assign the new role to their profile
        await member.add_roles(role)

        # Announce the milestone achievement in a designated channel named 'modlogs'
        channel = discord.utils.get(guild.text_channels, name="modlogs")
        if channel:
            embed = discord.Embed(
                title="🎤 Voice Level Milestone Reached!",
                description=f"Congratulations {member.mention}! You've reached **Level {level}**!",
                color=discord.Color.gold()
            )
            embed.add_field(name="New Rank Unlocked", value=f"**{rank_name}** (Role added to profile!)", inline=False)
            await channel.send(embed=embed)
            
    except discord.Forbidden:
        print(f"ERROR: Missing permissions to create or assign roles for {rank_name}. Check bot role hierarchy!")
    except Exception as e:
        print(f"ERROR in handle_milestone_reward: {e}")

@bot.command(name="rank", aliases=["level"])
@commands.has_role("Archangels")
async def rank(ctx, member: discord.Member = None):
    """Check your or another member's current voice level and rank from the database."""
    target = member or ctx.author
    
    conn = sqlite3.connect("voice_levels.db")
    cursor = conn.cursor()
    cursor.execute("SELECT xp, level FROM users WHERE user_id = ?", (target.id,))
    result = cursor.fetchone()
    conn.close()

    if result:
        current_xp, current_level = result
    else:
        current_xp, current_level = 0.0, 1

    current_xp = round(current_xp, 2)
    next_xp = calculate_xp_for_level(current_level)
    
    rank_name = "None"
    for lvl in sorted(RANK_NAMES.keys(), reverse=True):
        if current_level >= lvl:
            rank_name = RANK_NAMES[lvl]
            break

    embed = discord.Embed(title=f"📊 Voice Stats for {target.name}", color=discord.Color.blue())
    embed.add_field(name="Level", value=str(current_level), inline=True)
    embed.add_field(name="Rank", value=rank_name, inline=True)
    embed.add_field(name="XP", value=f"{current_xp} / {next_xp}", inline=False)
    
    await ctx.send(embed=embed)

@bot.command(name="leaderboard", aliases=["lb"])
@commands.has_role("Archangels")
async def leaderboard(ctx):
    """Shows the top 10 members with the highest voice XP and levels."""
    conn = sqlite3.connect("voice_levels.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, xp, level FROM users ORDER BY xp DESC LIMIT 10")
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        await ctx.send("No voice data recorded yet!")
        return

    embed = discord.Embed(title="🏆 Voice XP Leaderboard", color=discord.Color.gold())
    
    for idx, (user_id, xp, level) in enumerate(rows, start=1):
        user = ctx.guild.get_member(user_id)
        name = user.name if user else f"User ID: {user_id}"
        embed.add_field(
            name=f"#{idx} {name}", 
            value=f"Level: **{level}** | XP: **{round(xp, 2)}**", 
            inline=False
        )

    await ctx.send(embed=embed)

@bot.command(name="testrole")
@commands.has_role("Archangels")
async def testrole(ctx, member: discord.Member, *, rolename: str):
    """Manually test role assignment and see any errors in VS Code."""
    try:
        role = discord.utils.get(ctx.guild.roles, name=rolename)
        if not role:
            role = await ctx.guild.create_role(name=rolename)
        await member.add_roles(role)
        await ctx.send(f"Successfully assigned {rolename} to {member.mention}!")
    except Exception as e:
        await ctx.send(f"Failed! Check terminal for error.")
        print(f"TESTROLE ERROR: {e}")

# Error handler for missing role permission on commands
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingRole):
        await ctx.send("❌ You must have the **Archangels** role to use this command.")
    else:
        raise error

# Replace 'YOUR_BOT_TOKEN' with your actual Discord Bot Token
bot.run("MTUzOTkxOTQwODQzOTIzMDQ4NA.GtLdNg.bQehL4QQWItT1FBE5YPZuVHLB5pag7_0uPHwg0")