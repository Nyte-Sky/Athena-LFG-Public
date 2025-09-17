import discord
from discord.ext import commands, tasks
import aiosqlite
import time
import datetime
import string
import asyncio
import bot_creds
import aiohttp

global blue, purple, maxi

blue = 0x668db8
purple = 0x8647bb
maxi = 4

# Bot setup
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='-', intents=intents)

# Function to initialize the database and create the table if it doesn't exist
async def init_db():
    async with aiosqlite.connect('bot_data.db') as db:
        # Create 'users' table
        await db.execute('''CREATE TABLE IF NOT EXISTS users (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            discord TEXT NOT NULL,
                            uuid TEXT NOT NULL,
                            left INTEGER
                        )''')

        # Create 'LFG' table with the correct schema
        await db.execute('''CREATE TABLE IF NOT EXISTS LFG (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            inParty INTEGER NOT NULL,
                            wanted INTEGER NOT NULL,
                            starReq INTEGER,
                            fkdrReq REAL,
                            members TEXT,
                            channelIDS TEXT,
                            partyStars INTEGER,
                            partyFKDR INTEGER,
                            fruit_id TEXT,
                            membersIDS TEXT,
                            removal_time TIMESTAMP NOT NULL
                        )''')

        # Commit changes
        await db.commit()

async def update_status():
    activity = discord.Activity(type=discord.ActivityType.listening, name="-lfg help")
    await bot.change_presence(status=discord.Status.online, activity=activity)

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user}')
    # Initialize the database
    await init_db()
    await update_status()
    check_entries.start()

@tasks.loop(minutes=1)
async def check_entries():
    await remove_old_entries()

### Helper functions

async def fetch_all_rows(table_name: str):
    async with aiosqlite.connect('bot_data.db') as db:
        query = f"SELECT * FROM {table_name}"
        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()
    return rows

async def add_lfg_entry(inParty, wanted, members, channelID, partyStars, partyFKDR, fruit_id, starReq, fkdrReq, membersID, removal_time):
    async with aiosqlite.connect('bot_data.db') as db:
        cursor = await db.execute(
            "INSERT INTO LFG (inParty, wanted, starReq, fkdrReq, members, channelIDS, fruit_id, partyStars, partyFKDR, membersIDS, removal_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (inParty, wanted, starReq, fkdrReq, members, channelID, fruit_id, partyStars, partyFKDR, membersID, removal_time)
        )
        await db.commit()
        last_row_id = cursor.lastrowid
    return last_row_id

async def remove_response(criteria, table_name):
    async with aiosqlite.connect('bot_data.db') as db:
        query = "DELETE FROM " + table_name + " WHERE " + " AND ".join([f"{col}=?" for col in criteria.keys()])
        await db.execute(query, tuple(criteria.values()))
        await db.commit()

async def search_responses(criteria, table_name, discord_name=None):
    async with aiosqlite.connect('bot_data.db') as db:
        conditions = []
        values = []

        for col, val in criteria.items():
            if not isinstance(val, tuple) or len(val) != 2:
                raise ValueError(f"Criteria value for '{col}' is not a tuple of (value, exact): {val}")

            value, exact = val
            if exact:
                conditions.append(f"{col} = ?")
            else:
                conditions.append(f"{col} >= ?")
            values.append(value)

        if discord_name:
            # Use LIKE to match the discord name in the members column
            conditions.append("members LIKE ?")
            values.append(f"% | {discord_name} | %")

        query = f"SELECT * FROM {table_name} WHERE " + " AND ".join(conditions)
        async with db.execute(query, tuple(values)) as cursor:
            rows = await cursor.fetchall()

    return rows

async def get_minecraft_uuid(username):
    url = f"https://api.mojang.com/users/profiles/minecraft/{username}"
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status == 200:
                data = await response.json()
                return data.get('id')
            else:
                return None

async def get_minecraft_username(uuid):
    url = f"https://api.mojang.com/user/profile/{uuid}"
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status == 200:
                data = await response.json()
                return data.get('name')
            else:
                return None

async def modify_table(criteria, table_name, rowID, rowIDvalue):
    async with aiosqlite.connect('bot_data.db') as db:
        # Create the SET clause for the SQL UPDATE statement
        set_clause = ", ".join([f"{col} = ?" for col in criteria.keys()])

        # The SQL query to update the table
        query = f"UPDATE {table_name} SET {set_clause} WHERE {rowID} = ?"

        # Extract the values for the SET clause
        values = list(criteria.values())

        # Append the rowIDvalue to the values list
        values.append(rowIDvalue)

        # Execute the SQL query
        await db.execute(query, tuple(values))

        # Commit the changes
        await db.commit()

async def search_responses_exclusive(criteria, table_name, discord_name=None):
    async with aiosqlite.connect('bot_data.db') as db:
        conditions = []
        values = []

        # Processing criteria
        for col, val in criteria.items():
            if not isinstance(val, tuple) or len(val) != 2:
                raise ValueError(f"Criteria value for '{col}' is not a tuple of (value, exact): {val}")

            value, exact = val
            if exact:
                conditions.append(f"{col} = ?")
            else:
                conditions.append(f"{col} >= ?")
            values.append(value)

        if discord_name:
            # Use NOT LIKE to exclude the discord name in the members column
            conditions.append("members NOT LIKE ?")
            values.append(f"% | {discord_name} | %")

        query = f"SELECT * FROM {table_name} WHERE " + " AND ".join(conditions)
        async with db.execute(query, tuple(values)) as cursor:
            rows = await cursor.fetchall()

    return rows

async def get_discord(player):
    stats = await fetch_bedwars_stats(player)
    if stats['success']:
        return {'success': True, 'discord': stats['discord']}
    else:
        return {'success': False, 'embed': stats['embed']}

def stars_from_xp(xp):
    thresholds = [500, 1000, 2000, 3500] + [5000] * 95  # Generate list of thresholds

    star_count = 0
    index = 0
    
    while xp >= 0 and index < len(thresholds):
        xp -= thresholds[index]
        index = (index + 1) % len(thresholds)
        star_count += 1

    return star_count - 1

async def DC_add_response(discord_id, uuid):
    async with aiosqlite.connect('bot_data.db') as conn:
        # Execute SQL command to insert into users table
        await conn.execute("INSERT INTO users (discord, uuid, left) VALUES (?, ?, ?)", (discord_id, uuid, maxi))
        
        await conn.commit()  # Commit the changes

async def fetch_bedwars_stats(player, uuidOR=False):
    base_url = "https://api.hypixel.net/player"
    api_key = bot_creds.hypixel_key()

    logging = False
    star_log = False
    disc_log = False

    if uuidOR:
        UUID = player
    else:
        UUID = await get_minecraft_uuid(player)
        if not UUID:
            embed = create_embed("Invalid Username", purple, "The username provided does not exist.")
            return {'success': False, 'embed': embed}

    params = {
        "key": api_key,
        "uuid": UUID,
    }
    
    url = f"{base_url}?key={api_key}&uuid={UUID}"
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, params=params) as response:
            if response.status == 429:
                retry_after = response.headers.get('Retry-After')
                if retry_after:
                    retry_after_seconds = int(retry_after)
                    embed = discord.Embed(title="Rate Limit Exceeded", description=f"Waiting for {retry_after_seconds} seconds before retrying.", color=purple)
                    return {'success': False, 'embed': embed}
            
            if response.status == 200:
                data = await response.json()

                if data['success']:
                    player_data = data['player']
                    if player_data is None:
                        embed = discord.Embed(title="Invalid Username", description="The username provided has never logged in to Hypixel.", color=purple)
                        return {'success': False, 'embed': embed}
                        
                    if 'stats' in player_data and 'Bedwars' in player_data['stats']:
                        bedwars_stats = player_data['stats']['Bedwars']
                        
                        solo_wins = bedwars_stats.get('eight_one_wins_bedwars', 0)
                        doubles_wins = bedwars_stats.get('eight_two_wins_bedwars', 0)
                        triples_wins = bedwars_stats.get('four_three_wins_bedwars', 0)
                        fours_wins = bedwars_stats.get('four_four_wins_bedwars', 0)
                        
                        solo_final_deaths = bedwars_stats.get('eight_one_final_deaths_bedwars', 0)
                        doubles_final_deaths = bedwars_stats.get('eight_two_final_deaths_bedwars', 0)
                        triples_final_deaths = bedwars_stats.get('four_three_final_deaths_bedwars', 0)
                        fours_final_deaths = bedwars_stats.get('four_four_final_deaths_bedwars', 0)
                        
                        solo_final_kills = bedwars_stats.get('eight_one_final_kills_bedwars', 0)
                        doubles_final_kills = bedwars_stats.get('eight_two_final_kills_bedwars', 0)
                        triples_final_kills = bedwars_stats.get('four_three_final_kills_bedwars', 0)
                        fours_final_kills = bedwars_stats.get('four_four_final_kills_bedwars', 0)
                        
                        total_wins = solo_wins + doubles_wins + triples_wins + fours_wins
                        total_final_deaths = solo_final_deaths + doubles_final_deaths + triples_final_deaths + fours_final_deaths
                        total_final_kills = solo_final_kills + doubles_final_kills + triples_final_kills + fours_final_kills

                        total_bedwars_xp = bedwars_stats.get('Experience', 0)
                        total_star_level = stars_from_xp(total_bedwars_xp)
                        
                        if total_final_deaths > 0:
                            total_fkdr = round(total_final_kills / total_final_deaths, 2)
                        else:
                            total_fkdr = 0.0

                        if logging:
                            with open('debug_log.txt', 'a', encoding='utf-8') as f:
                                f.write(f"Player: {player}, API Response: {data}\n")
                    
                        try:
                            hyp_disc = player_data['socialMedia']['links'].get('DISCORD', 0)
                        except KeyError:
                            embed = create_embed("No account linked", purple, "This player does not have a discord account linked")
                            return {'success': False, 'embed': embed}
                        
                        if disc_log:
                            with open('disc_log.txt', 'a', encoding='utf-8') as f:
                                f.write(f"Player: {player}, Discord: {discord}\n")

                        
                        return {
                            'success': True,
                            'total_wins': total_wins,
                            'total_fkdr': total_fkdr,
                            'total_star_level': total_star_level,
                            'discord': hyp_disc,
                            'embed': None  # No error embed if successful
                        }
                    else:
                        embed = discord.Embed(title="Command Failed", description="Bedwars stats not found for this player.", color=purple)
                        return {'success': False, 'embed': embed}
                else:
                    embed = discord.Embed(title="Command Failed", description="Player not found or API key is invalid.", color=purple)
                    return {'success': False, 'embed': embed}
            
            embed = discord.Embed(title="Command Failed", description=f"Failed to fetch data from Hypixel API. Status code: {response.status}", color=purple)
            return {'success': False, 'embed': embed}

# Function to create an embed for feedback
def create_embed(title, color, description):
    embed = discord.Embed(title=title, description=description, color=color)
    return embed

def validate(inp, typ):
    syntax_error_full = create_embed("LFG Find", blue, "Use the syntax `-lfg find [inParty]/[wanted] [starReq]*+ [fkdrReq]fkdr+`.\n`[starReq]` and `[fkdrReq]` are optional.\nFor example, the command `-lfg find 1/3 100*+` looks for a 3s party with a 100 star requirement.\nSimilarly `-lfg find 1/3 100*+ 10fkdr+` looks for the same party, but with a 10 fkdr requirement.")
    syntax_error_small = create_embed("LFG Find", blue, "Use the syntax `-lfg find [inParty]/[wanted] [starReq]*+ [fkdrReq]fkdr+`.\n`[starReq]` and `[fkdrReq]` are optional.")
    valid = True
    embed = None
    starOrFkdr = None
    #print("Validating: '" +inp + "' for "+ typ)
    match typ:
        case 'inParty': # digit
            if inp not in string.digits:
                embed = create_embed("Incorrect Syntax", purple, "Incorrect: `"+inp+"`. Correct: digit 1-8.")
                valid = False
        case 'wanted': # digit
            if inp not in string.digits:
                embed = create_embed("Incorrect Syntax", purple, "Incorrect: `"+inp+"`. Correct: digit 1-8.")
                valid = False
        case 'req': # number
            if inp:
                if '*' in inp:
                    starOrFkdr = 'star'
                    req = inp.strip('*+')
                    try:
                        req = int(req)
                    except ValueError:
                        embed = create_embed("Incorrect Syntax", purple, "Incorrect: `"+req+"`. Correct: Number.")
                        valid = False
                elif 'fkdr' in inp:
                    starOrFkdr = 'fkdr'
                    req = inp.strip('fkdr+')
                    try:
                        req = float(req)
                    except ValueError:
                        embed = create_embed("Incorrect Syntax", purple, "Incorrect: `"+req+"`. Correct: Number")
                        valid = False
                else:
                    embed = create_embed("Incorrect Syntax", purple, "Incorrect: `"+inp+"`. Correct: Star or FKDR requirement followed by `*+` or `fkdr+`.")
                    embed.add_field(name="Correct example", value="`100*+` or `4fkdr+`", inline=False)
                    valid = False
            else:
                embed = None
                valid = True
    if not valid: error = embed
    else: error = None
    return valid, error

async def get_username_from_id(bot, user_id: int) -> str:
    try:
        user = await bot.fetch_user(user_id)
        return user.name
    except discord.NotFound:
        return None
    except discord.HTTPException as e:
        print(f"HTTP Exception: {e}")
        return None

def trueList(names_str):
    # Split the string by ' | '
    split_names = names_str.split(' | ')
    
    # Remove empty strings and strip any leading/trailing spaces
    cleaned_names = [name.strip() for name in split_names if name.strip()]
    
    return cleaned_names

async def fullPartyCheck(id):
    rows = await search_responses({'id': (id, True)}, 'LFG')
    if not rows:
        return False
    inParty = rows[0][1]
    wanted = rows[0][2]
    if inParty >= wanted:
        return True
    else:
        return False

async def ghostPartyCheck(id):
    rows = await search_responses({'id': (id, True)}, 'LFG')
    if not rows:
        return False
    inParty = rows[0][1]
    members = rows[0][5]
    if members == '' or inParty <= 0:
        return True
    else:
        return False

async def fullPartyNotif(id, bot):
    rows = await search_responses({'id': (id, True)}, 'LFG')
    channels = trueList(rows[0][6])
    users = trueList(rows[0][5])
    usersIDS = trueList(rows[0][10])
    mc_users = []
    for userID in usersIDS:
        uuids = await search_responses({'discord': (userID, True)}, 'users')
        uuid = uuids[0][2]
        mc_user = await get_minecraft_username(uuid)
        mc_users.append(mc_user)
    
    userChannels = {}
    for i in range(len(users)):
        userChannels[usersIDS[i]] = [bot.get_channel(int(channels[i])), users[i], mc_users[i]]
    leader = {'user': users[0], 'mc': mc_users[0]}
    
    for user, info in userChannels.items():
        users_mine = [x for x in usersIDS if x != user]
        mc_users_mine = [x for x in mc_users if x != info[2]]
        partying = "You will be partying with: "
        
        for username in mc_users_mine:
            if True:
                if username != mc_users_mine[-1]:
                    partying = partying + '`'+username+'`, '
                else:
                    partying = partying + '`'+username+'`. '
                    
        if info[1] != leader['user']:
            embed = create_embed("Party ready", blue, f"<@{user}>, your party is ready! ID: `{id}`\n{partying}\n`{leader['mc']}` will /party you.")
        else:
            toParty = ''
            for username in mc_users_mine:
                if True:
                    if username != mc_users_mine[-1]:
                        toParty = toParty + '`'+username+'`, '
                    else:
                        toParty = toParty + '`'+username+'`. '
            embed = create_embed("Party ready", blue, f"<@{user}>, your party is ready! ID: `{id}`\n{partying}\nYou are the leader, so /party: {toParty}")
        await info[0].send(embed=embed)
    # All leave
    for userID in usersIDS:
        await leave_party(id, userID)

async def remove_old_entries():
    two_hours_ago = datetime.datetime.now() - datetime.timedelta(hours=2)
    async with aiosqlite.connect('bot_data.db') as db:
        await db.execute('DELETE FROM LFG WHERE removal_time <= ?', (two_hours_ago,))
        await db.commit()

### Util Commands

# Group command for database operations
@bot.group(name='db', invoke_without_command=True)
async def db(ctx):
    if str(ctx.author) in bot_creds.admins():
        embed = create_embed("Admin", blue, "Commands: `-db print`.")
        await ctx.send(embed=embed)

@db.command(name='print', aliases=['pr'])
async def print_db_command(ctx, table: str = 'users'):
    if str(ctx.author) in bot_creds.admins():
        rows = await fetch_all_rows(table)
        now = datetime.datetime.now()
        current_time = now.strftime("%H:%M:%S")
        
        # Print each row to the console
        print("\n[" + current_time + "]")
        for row in rows:
            print(row)
        
        # Create and send an embed message to Discord
        embed = discord.Embed(title="Command Executed", description='Database printed to console.', color=blue)
        await ctx.send(embed=embed)

@db.command(name = 'unlink')
async def force_unlink(ctx, userID: int = None):
    if str(ctx.author) in bot_creds.admins():
        if not userID: return
        await remove_response({'discord': str(userID)}, 'users')

@db.command(name = 'infin')
async def infin(ctx, userID: int = None):
    if str(ctx.author) in bot_creds.admins():
        if not userID: return
        await modify_table({'left': 10000}, 'users', 'discord', userID)

# Command to fetch Bedwars stats
@bot.command(name='stats')
async def bedwars_stats(ctx, *, player: str = None):
    if player is None:
        await ctx.send("Please provide a Minecraft username.")
        return
    
    stats = await fetch_bedwars_stats(player)

    if stats['success']:
        total_star_level = stats['total_star_level']
        fkdr = stats['total_fkdr']
        wins = stats['total_wins']

        embed = discord.Embed(title=f"{player}'s Bedwars Stats", color=blue)
        embed.add_field(name="Total Star Level", value=total_star_level)
        embed.add_field(name="Final K/D Ratio", value=fkdr)
        embed.add_field(name="Total Wins", value=wins)

        await ctx.send(embed=embed)
    else:
        await ctx.send(embed=stats['embed'])

# LFG Commands
@bot.group(name='lfg', invoke_without_command=True)
async def lfg(ctx):
    embed = create_embed("Athena LFG", discord.Color.blue(), "Welcome to Athena LFG.\nThis is a bot made for finding BedWars parties.")
    embed.add_field(name="Steps to get set up:", value="- Do `-lfg link` to link your accounts, so you can use this bot.\n- Find some parties with `-lfg find`.\n- Join a party with `-lfg join`.", inline=False)
    embed.add_field(name="All `-lfg` subcommands:", value="`find (f)`, `link`, `unlink`, `join (j)`, `leave (l)`, `list`."+"\n\nI work across servers! [Invite me](https://discord.com/oauth2/authorize?client_id=1254874119472812082&permissions=68672&integration_type=0&scope=bot)", inline=False)
    # embed.set_footer(text="I work across servers! [Invite me.](https://discord.com/oauth2/authorize?client_id=1254874119472812082&permissions=68672&integration_type=0&scope=bot)")
    await ctx.send(embed=embed)

# LFG Find
@lfg.command(name='find', aliases=['f'])
async def lfg_find(ctx, slash: str = None, req1: str = None, req2: str = None):
    syntax_error_full = create_embed("LFG Find", blue, "Use the syntax: \n`-lfg find [inParty]/[wanted] [starReq]*+ [fkdrReq]fkdr+`. \n`[starReq]` and `[fkdrReq]` are optional.")
    syntax_error_small = create_embed("LFG Find", blue, "Use the syntax -lfg find [inParty]/[wanted] [starReq]*+ [fkdrReq]fkdr+. \n[starReq] and [fkdrReq] are optional.")
    async def find(ctx, slash: str = None, req1: str = None, req2: str = None):
        valid = True
        if not slash or slash == 'help':
            embed = syntax_error_full
            embed.add_field(name="Example Usage", value="The command `-lfg find 1/3 100*+` looks for a 3s party with a 100 star requirement.\nSimilarly, `-lfg find 1/3 100*+ 10fkdr+` looks for the same party, but with a 10 fkdr requirement.")
            return embed, False, False, None
        else:
            if True:
                if '/' not in slash:
                    embed = create_embed("Incorrect Syntax", purple, f"Incorrect: `{slash}`.\nCorrect example: `1/3`.")
                    return embed, False, False, None
                else:
                    inParty, wanted = slash.split('/')
                    valid, embed = validate(inParty, 'inParty')
                    if not valid:
                        return embed, False, False, None
                    valid, embed = validate(wanted, 'wanted')
                    if not valid:
                        return embed, False, False, None
                    valid, embed = validate(req1, 'req')
                    if not valid:
                        return embed, False, False, None
                    valid, embed = validate(req2, 'req')
                    if not valid:
                        return embed, False, False, None
                    
                    def starFKDRdiff(inp):
                        if not inp:
                            return (inp, 'neither')
                        if '*' in inp:
                            return (inp, 'star')
                        elif 'fkdr' in inp:
                            return (inp, 'fkdr')
                    
                    req1 = starFKDRdiff(req1)
                    req2 = starFKDRdiff(req2)

                    if req1[1] == 'neither': # both none
                        starReq = 0
                        fkdrReq = 0.0
                        
                    elif req1[1] == 'star':

                        if req2[1] == 'neither':
                            starReq = int(req1[0].strip('*+'))
                            fkdrReq = 0.0
                        elif req2[1] == 'star':
                            embed = create_embed("Invalid Syntax", purple, "Two star requirements given.")
                            return embed, False, False, None
                        elif req2[1] == 'fkdr':
                            starReq = int(req1[0].strip('*+'))
                            fkdrReq = float(req1[0].strip('fkdr+'))

                    elif req1[1] == 'fkdr':
                        if req2[1] == 'neither':
                            starReq = 0
                            fkdrReq = float(req1[0].strip('fkdr+'))
                        elif req2[1] == 'star':
                            starReq = int(req2[0].strip('*+'))
                            fkdrReq = float(req1[0].strip('fkdr+'))
                        elif req2[1] == 'fkdr':
                            embed = create_embed("Invalid Syntax", purple, "Two FKDR requirements given.")
                            return embed, False, False, None                   

                criteria = {'discord': (str(ctx.author.id), True)}
                rows = await search_responses(criteria, table_name='users')
                if not rows:
                    embed = create_embed("You must link your discord and minecraft accounts first.", purple, "Use `-lfg link` to do so.")
                    return embed, False, False, None
                remaining = rows[0][3] - 1
                if remaining < 0:
                    embed = create_embed("Request Denied: Limit reached", purple, f"You cannot look for/be in more than {maxi} parties at a time. Do -lfg leave [id] to free up space.")
                    return embed, False, False, None
                else:
                    # fruit_id = fruits[remaining]
                    uuid = rows[0][2]
                    stats = await fetch_bedwars_stats(uuid, True)
                    if stats['success']:
                        ownFkdr = float(stats['total_fkdr'])
                        ownStars = int(stats['total_star_level'])
                        if ownFkdr < fkdrReq or ownStars < starReq:
                            embed = create_embed("Request Denied: Higher Stats", purple, "You cannot look for parties with higher stats than yours.")
                            return embed, False, False, None
                        else:
                            # Seperates into join/create
                            criteria = {
                                'wanted': (wanted, True),
                                'starReq': (starReq, False),
                                'fkdrReq': (fkdrReq, False)
                            }

                            rows = await search_responses_exclusive(criteria, 'LFG', str(ctx.author))
                            rows_dict = {}

                            def prettyRows(rows):
                                embed = create_embed("Parties found.", blue, "Choose from list below and use `-lfg join [id]` to join one.")
                                for lists in rows:
                                    # Check that the sublist is not empty and has the required indices
                                    if len(lists[1]) > 0 and len(lists[1][0]) >= 9:
                                        response = f"`{lists[1][0][1]}/{lists[1][0][2]} Total {lists[1][0][7]}✫ Total {lists[1][0][8]} FKDR`, ID:`{lists[1][0][0]}`"
                                        embed.add_field(name="1st in "+lists[0], value=response, inline=False)
                                        valid = True
                                    else:
                                        response = "Data is missing or incomplete."
                                        embed.add_field(name=lists[0], value=response, inline=False)
                                        valid = False
                                return embed, valid

                            
                            if rows: # JOIN
                                
                                # Sort by number of members (index 1)
                                sorted_by_members = sorted(rows, key=lambda x: x[1], reverse=True)
                                byMembers = ('No. Members', sorted_by_members, ':one:')
                                
                                # Sort by total stars (index 7)
                                sorted_by_stars = sorted(rows, key=lambda y: y[7], reverse=True)
                                byStars = ('Total Stars', sorted_by_stars, ':two:')

                                # Sort by total stars (index 8)
                                sorted_by_fkdr = sorted(rows, key=lambda z: z[8], reverse=True)
                                byFkdr = ('Total FKDR', sorted_by_fkdr, ':three:')
                                
                                all_rows = [byMembers, byStars, byFkdr]
                                
                                embed, valid = prettyRows(all_rows)
                                return embed, valid, False, None
                            else: # ADD
                                removal_time = datetime.datetime.now()
                                id = await add_lfg_entry(inParty, wanted, ' | '+str(ctx.author)+' | ', ' | '+str(ctx.channel.id)+' | ', ownStars, ownFkdr, 'reduntant', starReq, fkdrReq, ' | '+str(ctx.author.id)+' | ', removal_time)
                                await modify_table({'left':remaining}, 'users', 'discord', ctx.author.id)
                                embed = create_embed("Your party request was added.", blue, f"There were no available parties so your request was added.\n`{inParty}/{wanted} {starReq}✫+ {fkdrReq}FKDR+`, ID: `{id}`\nRemeber your ID, you will need it if you want to leave your party.")
                                return embed, False, True, id
                    else:
                        embed = stats['embed'] # stat error
                        return embed, False, False, None

    embed, valid, add, id = await find(ctx, slash, req1, req2)
    message = await ctx.send(embed=embed)
    if add:
        full = await fullPartyCheck(id)
        if full:
            await fullPartyNotif(id, bot)
        empty = await ghostPartyCheck(id)
        if empty:
            await remove_response({'id': int(id)}, 'LFG')

# LFG Create Command
'''
@lfg.command(name='create', aliases=['c'])
async def lfg_create(ctx, slash: str, starReq: str = None, fkdrReq: str = None):
    syntax_error_small = create_embed("LFG Create", blue, "Use the syntax `-lfg create [inParty] [wanted] [starReq]*+ [fkdrReq]fkdr+`.\n`[starReq]` and `[fkdrReq]` are optional.")

    if '/' not in slash:
        embed = syntax_error_small
        embed = create_embed("Incorrect Syntax", value="Missing `[inParty]/[wanted]`. Correct example: `1/2`", inline=False)
        embed.set_footer(text="-lfg create help")
        await ctx.send(embed=embed)
        return

    inParty, wanted = slash.split('/')
    
    # Validate inputs
    valid, embed = validate(inParty, 'inParty')
    if not valid:
        await ctx.send(embed=embed)
        return
    valid, embed = validate(wanted, 'wanted')
    if not valid:
        await ctx.send(embed=embed)
        return
    valid, embed = validate(starReq, 'req')
    if not valid:
        await ctx.send(embed=embed)
        return
    valid, embed = validate(fkdrReq, 'req')
    if not valid:
        await ctx.send(embed=embed)
        return
    
    # Set defaults if reqs are not provided
    if starReq: starReq = int(starReq.strip('*+'))
    else: starReq = 0
    if fkdrReq: fkdrReq = float(fkdrReq.strip('fkdr+'))
    else: fkdrReq = 0.0

    criteria = {'discord': (str(ctx.author.id), True)}
    rows = await search_responses(criteria, table_name='users')
    if not rows:
        embed = create_embed("You must link your discord and minecraft accounts first.", purple, "Use `-lfg link` to do so.")
        await ctx.send(embed=embed)
        return
    
    remaining = rows[0][3] - 1
    if remaining < 0:
        embed = create_embed("Request Denied: Limit reached", purple, f"You cannot look for/be in more than {maxi} parties at a time. Do `-lfg leave [id]` to free up space.")
        await ctx.send(embed=embed)
        return

    uuid = rows[0][2]
    stats = await fetch_bedwars_stats(uuid, True)
    if stats['success']:
        ownFkdr = float(stats['total_fkdr'])
        ownStars = int(stats['total_star_level'])
        if ownFkdr < fkdrReq or ownStars < starReq:
            embed = create_embed("Request Denied: Higher Stats", purple, "You cannot look for parties with higher stats than yours.")
            await ctx.send(embed=embed)
            return
        else:
            id = await add_lfg_entry(inParty, wanted, ' | '+str(ctx.author)+' | ', ' | '+str(ctx.channel.id)+' | ', ownStars, ownFkdr, 'reduntant', starReq, fkdrReq, ' | '+str(ctx.author.id)+' | ')
            await modify_table({'left': remaining}, 'users', 'discord', ctx.author.id)
            embed = create_embed("Your party request was added.", blue, f"There were no available parties so your request was added.\n`{inParty}/{wanted} {starReq}✫+ {fkdrReq}FKDR+`, ID: `{id}`")
            embed.set_footer(text="Remember your ID, you will need it if you want to leave your party.")
            await ctx.send(embed=embed)
            full = await fullPartyCheck(id)
            if full:
                await fullPartyNotif(id, bot)
            empty = await ghostPartyCheck(id)
            if empty:
                await remove_response({'id': int(id)}, 'LFG')
    else:
        embed = stats['embed']  # stat error
        await ctx.send(embed=embed)
    if True:
        full = await fullPartyCheck(id)
        if full:
            await (id, bot)
        empty = await ghostPartyCheck(id)
        if empty:
            await remove_response({'id': int(id)}, 'LFG')'''

@lfg.command(name='list')
async def lfg_list(ctx):
    authorUser = str(ctx.author)
    parties = await search_responses({}, 'LFG', authorUser)
    if not parties:
        embed = create_embed('You are not in any parties.', blue, 'Join one using `-lfg join`, or find one with `-lfg find`.')
        await ctx.send(embed=embed)
        return
    partiesStr = ''
    for party in parties:
        partiesStr = partiesStr + f"`{party[1]}/{party[2]} Total {party[7]}✫ Total {party[8]} FKDR`, ID:`{party[0]}`" + '\n'
    embed = create_embed(f'You are in {len(parties)} party/parties.', blue, partiesStr)
    await ctx.send(embed=embed)

@lfg.command(name='join', aliases=['j'])
async def lfg_join(ctx, fruit_id: str = None):
    if not fruit_id:
        embed = create_embed("Incorrect Syntax", purple, "Correct syntax is `-lfg join [tag]`.")
    elif not fruit_id.isdigit():
        embed = create_embed("Invalid ID", purple, f"`{fruit_id}` is not a valid tag.")
    else:
        valid, error = await join_party(fruit_id, str(ctx.author.id), str(ctx.channel.id))
        if not valid:
            match error:
                case 'Incorrect username':
                    embed = create_embed("Invalid Username", purple, f"`error` is not a valid minecraft username.")
                case 'dc_user missing':
                    embed = create_embed("Username not found", purple, f"`error` has not linked their discord account.")
                case 'No response':
                    embed = create_embed("No parties found", purple, f"No parties found with the tag `{fruit_id}`.")
                case 'Author not linked':
                    embed = create_embed("Accounts not linked", purple, f"To join a party you must first link your discord and minecraft accounts using `-lfg link`.")
                case 'inParty':
                    embed = create_embed("Already in party", purple, f"You are already in this party.")
                case 'Stats':
                    embed = create_embed("Error getting your stats", purple, f"There was an error getting your stats. Make sure you have linked your account.")
                case 'left':
                    embed = create_embed("Request Denied: Limit reached", purple, f"You cannot look for/be in more than {maxi} parties at a time. Do `-lfg leave [id]` to free up space.")
                case _:
                    print(error)
                    embed = create_embed("Error", purple, "Something went wrong. You should not be seeing this message.")
        else:
            embed = create_embed("Party Joined", blue, f"You have joined the party with the tag `{fruit_id}`.")
    await ctx.send(embed=embed)
    if valid:
        if await fullPartyCheck(fruit_id):
            await fullPartyNotif(fruit_id, bot)

@lfg.command(name='leave', aliases=['l'])
async def lfg_leave(ctx, fruit_id: str = None):
    if not fruit_id:
        embed = create_embed("Incorrect Syntax", purple, "Correct syntax is `-lfg join [tag]`.")
        valid = False
    elif not fruit_id.isdigit():
        embed = create_embed("Invalid ID", purple, f"`{fruit_id}` is not a valid tag.")
        valid = False
    else:
        valid, error = await leave_party(fruit_id, str(ctx.author.id))
        if not valid:
            match error:
                case 'Incorrect username':
                    embed = create_embed("Invalid Username", purple, f"`error` is not a valid minecraft username.")
                case 'dc_user missing':
                    embed = create_embed("Username not found", purple, f"`error` has not linked their discord account.")
                case 'No response':
                    embed = create_embed("No parties found", purple, f"No parties found with the tag `{fruit_id}`.")
                case 'Author not linked':
                    embed = create_embed("Accounts not linked", purple, f"To join a party you must first link your discord and minecraft accounts using `-lfg link`.")
                case 'inParty':
                    embed = create_embed("Not in party", purple, f"You are not in this party.")

                case _:
                    print(error)
                    embed = create_embed("Error", purple, "Something went wrong. You should not be seeing this message.")
        else:
            embed = create_embed("Party Left", blue, f"You have left the party with the tag `{fruit_id}`.")
    await ctx.send(embed=embed)
    if valid:
        if await ghostPartyCheck(fruit_id):
            await remove_response({'id': int(fruit_id)}, 'LFG')
    
@lfg.command(name='link')
async def lfg_link(ctx, username: str = None):
    if not username:
        embed = create_embed("LFG Link", blue, "1. If you haven't already, [link your discord account to hypixel.](https://youtu.be/gqUPbkxxKLI).\n2. Use `-lfg link [minecraft username]`.")
    else:
        get_disc = await get_discord(username)
        if get_disc['success']:
            hyp_disc = get_disc['discord']
            if str(hyp_disc) == str(ctx.author):
                criteria = {'discord': (ctx.author.id, True)}
                rows = await search_responses(criteria, table_name='users')
                if rows:
                    embed = create_embed("Already linked", purple, "Your discord account is already linked to this Minecraft account. You can use `-lfg unlink` to unlink.")
                else:
                    UUID = await get_minecraft_uuid(username)
                    await DC_add_response(ctx.author.id, UUID)
                    embed = create_embed("Linking successful", blue, "You can use `-lfg unlink` to unlink.")
            else:
                embed = create_embed("Usernames do not match", purple, f"Minecraft account `{username}` is not linked to discord account `{str(ctx.author)}`.")
        else:
            embed = get_disc['embed']
    await ctx.send(embed=embed)

@lfg.command(name='unlink')
async def lfg_unlink(ctx):
    criteria = {'discord': (str(ctx.author.id), True)}
    rows = await search_responses(criteria, 'users')
    if rows:
        author_user = str(ctx.author)
        party_rows = await search_responses({'fruit_id': ('reduntant', True)}, 'LFG', author_user)
        if party_rows:
            for row in party_rows:
                # print(f"Trying to leave party with id: {row[0]}")
                success, error = await leave_party(row[0], str(ctx.author.id))
            embed = create_embed("Unlinking successful", blue, "As a result, you left all your current parties.\nYou can use `-lfg link` to re-link.")
        else:
            embed = create_embed("Unlinking successful", blue, "You can use `-lfg link` to re-link.")    
    else:
        embed = create_embed("You do not have an account linked to your discord account.", purple, "You can use `-lfg link` to link one.")
    await remove_response({'discord': str(ctx.author.id)}, 'users')
    await ctx.send(embed=embed)

### Leave / Join

async def join_party(fruit_id, dc_id_joiner, author_channel): # fruit_id is actually id
    
    user_search = await search_responses({'discord':(dc_id_joiner, True)}, 'users')
    if not user_search:
        return False, 'Author not linked'
    remaining = user_search[0][3] - 1
    
    uuid = user_search[0][2]
    stats = await fetch_bedwars_stats(uuid, True)
    if not stats['success']:
        return False, 'Stats'
    ownFkdr = float(stats['total_fkdr'])
    ownStars = int(stats['total_star_level'])
    
    author_user = await get_username_from_id(bot, int(dc_id_joiner))
    criteria = {'id': (fruit_id, True)}
    rows = await search_responses(criteria, 'LFG')
    
    if not rows:
        return False, 'No response'
    elif len(rows) > 1:
        return False, 'Too many rows'
    elif f' | {author_user} | ' in rows[0][5]:
        return False, 'inParty'
    elif remaining < 0:
        return False, 'left'
    else:
        criteria = {'inParty': rows[0][1] + 1,
                    'members': rows[0][5] + f' | {author_user} | ',
                    'channelIDS': rows[0][6] + f' | {author_channel} | ',
                    'partyStars': rows[0][7] + ownStars,
                    'partyFKDR': rows[0][8] + ownFkdr,
                    'membersIDS': rows[0][10] + f' | {dc_id_joiner} | '
                    }
        
        await modify_table(criteria, 'LFG', 'id', rows[0][0])
        await modify_table({'left': remaining}, 'users', 'discord', dc_id_joiner)
        return True, 'Success'

async def leave_party(fruit_id, dc_id_joiner): # fruit_id is actually id
    
    user_search = await search_responses({'discord':(dc_id_joiner, True)}, 'users')
    if not user_search:
        return False, 'Author not linked'
    remaining = user_search[0][3] + 1

    uuid = user_search[0][2]
    stats = await fetch_bedwars_stats(uuid, True)
    if not stats['success']:
        return False, 'Stats'
    ownFkdr = float(stats['total_fkdr'])
    ownStars = int(stats['total_star_level'])
    
    author_user = await get_username_from_id(bot, int(dc_id_joiner))
    criteria = {'id': (fruit_id, True)}
    rows = await search_responses(criteria, 'LFG')
    
    if not rows:
        return False, 'No response'
    elif len(rows) > 1:
        return False, 'Too many rows'
    elif not f' | {author_user} | ' in rows[0][5]:
        return False, 'inParty'
    else:
        channels = trueList(rows[0][6])
        users = trueList(rows[0][5])
        userChannels = {}
        for i in range(len(users)):
            userChannels[users[i]] = channels[i]
        
        criteria = {'inParty': rows[0][1] - 1,
                    'members': rows[0][5].replace(f' | {author_user} | ', '', 1),
                    'channelIDS': rows[0][6].replace(f' | {userChannels[author_user]} | ', '', 1),
                    'partyStars': rows[0][7] - ownStars,
                    'partyFKDR': rows[0][8] - ownFkdr,
                    'membersIDS': rows[0][10].replace(f' | {dc_id_joiner} | ', '', 1)
                    }
        
        await modify_table(criteria, 'LFG', 'id', rows[0][0])
        await modify_table({'left': remaining}, 'users', 'discord', dc_id_joiner)
        if await ghostPartyCheck(fruit_id):
            await remove_response({'id': int(fruit_id)}, 'LFG')
        return True, 'Success'

bot.run(bot_creds.token())
