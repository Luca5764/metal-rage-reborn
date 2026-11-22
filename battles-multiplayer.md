---
title: "Battles & multiplayer"
---

# Battles & multiplayer

[Project page](./) · [How to read these notes](how-to-read.html)

Notes on battle start, in-battle packets, joining a running battle, host change, leaving and the end of a battle, written in November 2026 from my test implementation for the Taiwanese client (*鐵影特攻 Online*). Conventions, evidence labels and the DLL versions the addresses refer to are in [How to read these notes](how-to-read.html).

**Conclusions only: no server code, no raw logs, no network addresses.**

---

## 1. Battle start

### 1.1 Sequence (P2P: the room host's client hosts the match)

| # | Dir | Opcode | Name | To | Notes |
|---|---|---|---|---|---|
| 1 | C→S | `0x00222103` | host presses Start / F5 (`Game_Start_CN` by convention) | — | the server checks first, see 1.3 |
| 2 | S→C | `0x00420111` | `Game_Wait_SN`, empty body | every member | clears battle data, switches to scene 6 |
| 3 | S→C | `0x00222112` | `Game_User_SN` | every member | player table: team, mech, level |
| 4 | S→C | `0x00222111` | `Game_Info_SN` | every member | map, mode, time limit (+0x13, minutes) |
| 5 | S→C | `0x00222102` | `Game_Ready_SN` | every member | |
| 6 | S→C | `0x00222104` | `Game_Start_SN`, status 0 | every member | a non-zero status refuses the start (1.3) |
| 7 | S→C | `0x00420113` | `Ready_Host_SQ`, 6 bytes: u16 0, u32 0 | **host only** | the host opens its listen server |
| 8 | C→S | `0x00420114` | `Ready_Host_CA` (name by convention) | — | 8-byte body: +0x00 u16 0, +0x02 u32 result (0 = listening, `0xFFFFFFFF` = no listen object), +0x06 u16 the port it listens on. Built at `0x107d90f0` (result at `0x107d918b`, port at `0x107d91a4`). |
| 9 | S→C | `0x00420115` | `Ready_Host_SN` | each guest | the host's address and port (1.2) |
| 10 | S→C | `0x00420116` | `Ready_Success_SN` | each guest right after its `0x00420115`; the host after its own CA | fires `NETWORK_GAME_START`: the client travels |
| 11 | C→S | `0x00420117` | `Battle_Success_CN` | — | map loaded |
| 12 | C→S | `0x00230151` | `BeginRound_CN` | — | from the host |
| 13 | S→C | `0x00230152` | `BeginRound_SN` | everyone in the battle | |
| 14 | S→C | `0x00230104` | `Respawn_SN` | everyone in the battle | +0x0A UserIndex: spawns that player's mech |

- Steps 2–7 go out on timers in my implementation: +0 / +60 / +150 / +300 / +300 / +450 ms, plus a second `Game_Info_SN` at +600 ms. That is what works for me, not a client requirement I have measured.
- **Guests wait on the host.** Nothing tells a guest where to connect until the host's client answers step 7. If that answer never comes, or the server drops it, every guest stays on the loading/room screen while the host loads alone.
- Steps 2, 3, 4, 7, 13 and 14 are confirmed by disassembly and in-game tests. Steps 5, 6, 9 and 10 have their names from the client dispatcher. Steps 1 and 8 are named by convention. Step 8's layout is from its builder in the DLL and matches what clients send.

### 1.2 `Ready_Host_SN 0x00420115`: what guests get
- Body: +0x00 u16 port (copy it from the host's `Ready_Host_CA` +0x06, don't assume 30907), +0x02 u8 0, +0x03 ASCII string + NUL. Size the body to fit the string.
- **Put only the host's IPv4 address in the string.** The client builds the travel URL itself, as `<string>:<port>/<its own map>?team=…`, and the field is short. Tested in-game: with `<ip>/Map_PC04` in the field, a guest's client log showed the string cut after `/M` and the map load failed; with the bare address it travelled normally. An even longer string that my implementation cut off itself crashed clients.
- The address must be one the guests can reach. A host that logs in through the loopback address or `localhost` gives guests an address that points at themselves.

### 1.3 When the start can't go ahead
- **Refuse before anything moves:** send the host `Game_Start_SN 0x00222104` with body u16 status 1 at +0x00 and a u32 message key at +0x02, and send nothing else. The handler (`0x107eccb0`) passes the key to `Event_Call`, and the room page shows the text for that key from `ZNetwork.twt` as a popup. I use:
  - `0x00A30223`: all participating users must be ready before the game can start;
  - `0x00A30222`: not enough players are ready, so the game cannot start (I use it when one team is empty in a mode that needs both).
- The client does not check readiness itself: the host can press Start while a guest is not ready. The original server must have refused it, since that text exists in the client.
- **Abort after the start began:** `Ready_Failed_SN 0x00420112`, empty body. The handler is in the game dispatcher (scene 6 only; export thunk `0x10702ff9` → body `0x107d5930`). DLL reading: on a player client (`GIsClient`) it fires `NETWORK_GAME_LEAVE` with `HOST_NOTING` and changes to scene 5 (the room); on a dedicated host it ends the dedicated session and changes to scene 1. It fits the cases where the host's `Ready_Host_CA` is too short or reports a listen failure, or where you have no usable host address: guests would go back to the room instead of sitting on a dead loading screen. **I have not sent it to real clients yet**, so treat this as DLL reading only. Because it is scene-6 only, it does nothing for a client that is still on the room page, for example after a refused `Game_Start_SN`.
- Whatever you do on a failed start, put the room back into its "not playing" state.

## 2. In battle

**Battle CNs arrive on the host's connection.** In a same-machine two-client run, `BeginRound_CN 0x00230151`, `ChangeSlot_CN 0x00230101` and `Respawn_CN 0x00230103` all arrived on the host's game-server connection, while the guest's connection carried only keepalives `0x00020083`. Use the UserIndex in the body to tell whose action it is. I have only checked those three CNs in that run; that every battle CN works this way is a hypothesis (section 7).

| Finding | Evidence |
|---|---|
| `Death_CN 0x00230123`, 11 bytes LE: +0x00 attacker u16, +0x02 victim u16, +0x04 DeathType u8 (1–4, collapsed from a 26-way jump table), +0x05 Critical u8, +0x06 KillType u8, +0x07 KillWeapon u32 (an ItemIndex). Built at `0x107d9a05` / `0x107d9a1b`. Environmental deaths have attacker 0. | DLL. The last three field names come from the `Death_SN` handler's pushes (`0x107db6a2`–`0x107db6be`), which line up with the log format string at `0x1082be78`. One KillWeapon value matched a real weapon ItemIndex. How the kill-feed icon uses KillType / KillWeapon is unknown. |
| `Death_SN 0x00230124`: victim at +0x0C. I answer every `Death_CN` by sending it (body 0x51 bytes) to everyone in the battle. | DLL, tested in-game |
| `ChangeSlot_CN 0x00230101` (UserIndex u16, slot u8 1..8) → `ChangeSlot_SN 0x00230102` (+0x0A UserIndex, +0x0C slot) → `Respawn_CN 0x00230103` → `Respawn_SN`. In PvE this is the mech pick at start and after death. | DLL for the fields read; tested in-game. The original SN's exact length and +0x06..+0x09 are unknown. |
| `Assist_CN 0x00230121`, 7 bytes: +0x02 UserIndex, +0x04 type, +0x06 value. Sent as the damaged mech's remaining health crosses 20 % bands: just before a death I saw values 80 → 60 → 40 → 20 → 0. `Assist_SN 0x00230122`: +0x0A / +0x0C two UserIndex values plus two values. **Answer with the full 25-byte body.** The success path of the handler (`0x107d5fa0`) reads up to +0x18, past a 16-byte zero ACK. | DLL for the format; the 20 % meaning from UnrealScript and DLL |
| `Timeout_CN 0x00230111` is sent only in scene 6, by the host, while the game runs (about once a second). After the host's countdown reaches zero it is resent every tick. Use the first one after zero as "time up". | DLL, test log |
| **`Timeout_SN 0x00230112` (in battle) sets the team scoreboard.** Body 0x26 bytes. +0x02 u32 **must be 0**, or the client skips the whole packet. Two 14-byte records, red at +0x0A and blue at +0x18, each: Team u16, Score u16, Round u8, Alive u8, Try u16, Goal u16, Exp u32 (handler `0x107d7820`; gates at `0x107d7884` / `0x107d788f`). Team key: red 0, blue 1. **Send it after `Death_SN`**; sent before, the score gets reset to 0. The same opcode means something else outside battle. | DLL (record layout static, from the push order after `Log_Set 0x10703f4e`; Ghidra's argument order is wrong there); tested in-game: host and guest both showed 007:003. |
| The team keys follow the `Game_Info_SN 0x00222111` you send, not a fixed value: `Game_Info_Team_Set 0x1071a420` stores body+0x04 / +0x06, and `Game_Play_Start 0x10734050` copies them to where `Game_Score_Get` compares. Sending 0 / 1 is correct. The 1 / 2 values (`ClientRedIndex` / `ClientBlueIndex`) belong to the single-player tutorial (`execTutorial_Open 0x107301f0`). | DLL |
| `Game_Info_SN 0x00222111` body+0x0F: `0x107d4f94 cmp word [eax+0x1f],2` → `0x107d4fe3 sete` = IsQuater ("half"). Send 0 for team deathmatch, or the title shows "first half". | DLL; UnrealScript `ZScoreBoardTeamDM.uc:96-147`; tested in-game |
| `InstantRespawn_CN 0x00230105` → `InstantRespawn_SN 0x00230106` (PvE "instant respawn" item): after death the player picks a slot (`ChangeSlot_CN`), the client sends `InstantRespawn_CN`, and answering with `InstantRespawn_SN` respawns the mech at once. | Tested in-game once. Not a stability proof. |
| PvE lives: `Game_User_SN` record +0x64 is the item count the client adds to its 3 base lives (`0x10734495`). Lives refill at every round start; that is the stock `ZModePve.ModeReset_BD`. | DLL, UnrealScript; tested in-game |

## 3. Joining a battle in progress

I use one catch-up sequence for anyone who goes into a battle that is already running: a player who enters the room from the lobby mid-battle, or a room member who was not in the battle (not ready at the start, or left it) and presses Start.

| # | S→C | To | Notes |
|---|---|---|---|
| 1 | `Game_Wait_SN 0x00420111` | joiner | 400 ms after I accept the join (plus 1000 ms for a player coming straight from the lobby, 3.2) |
| 2 | `Game_Info_SN 0x00222111` | joiner | +60 ms |
| 3 | `Game_User_SN 0x00222112` | everyone in the battle | +60 ms. The joiner gets every record; players already in get only the joiner's record. The records the joiner gets for players already in carry their current in-battle mech (their last `ChangeSlot`), not the lobby pick. |
| 4 | `Ready_Host_SN 0x00420115` then `Ready_Success_SN 0x00420116` | joiner | right after step 3 is out. Use the host address and the port from the host's `Ready_Host_CA` at battle start, so keep them for the whole battle. |
| 5 | `Timeout_SN 0x00230112` | joiner | the current team score (section 2), in the mode's own unit: rounds won in sudden death and bomb, captures in capture mode, kills otherwise. I send none in occupation mode: this packet goes through the same score setter and overwrote the occupation score. Kill counts sent in capture mode showed up as the capture score. |

The joiner then connects to the host like any guest. When it arrives, the host's client sends `0x00420132` naming the joiner; I only log it. In my tests the time from `Ready_Success_SN` to that packet was 0.9–1.3 s.

### 3.1 The player table must arrive before `Ready_Success_SN`
- `Ready_Success_SN` fires `NETWORK_GAME_START`, and at that moment a non-host client builds its travel URL in `Game_Info_URL_Get` (`0x10733cf0`) from the format `start %s:%d/%s?team=%d` (UTF-16 string at `0x10814b34`). The team is `Game_User_Team_Get` for the player's own index (thunk `0x107024d7` → `0x1072d3a0`), which returns **255** when the player's own record is not in the table yet.
- I first sent the table 60 ms after `Ready_Success_SN`. A joining client's log showed `team=255` on one join and `team=0` on another with the same packets, so it was a race. Sending the table first (steps 3 → 4) is what my implementation does now.
- The host's branch of the same function builds the listen URL instead (`?Game=%s?MaxPlayers=%d?GoalScore=%d?TimeLimit=%d?...`), with GoalScore taken from the `Game_Info_SN` values (section 5.2).

### 3.2 Players coming straight from the lobby: delay `Game_Wait_SN`
- Failure I saw: the room page never opens, the lobby's waiting popup stays up, and `NETWORK_GAME_WAIT` / `NETWORK_GAME_START` go to the lobby page, which does not handle them. The player is stuck in the lobby. Sending `Ready_Success_SN` again does not help.
- Candidate mechanism (DLL): double-clicking a room opens the room page through `NETWORK_GOTO_ROOM`, which `User_Default_SN 0x00220233` (handler `0x107ee2d0`) only queues in `Event_Call` (`0x10728cc0`). The GUI gets it on the next `System_Tick` (`0x10731e90`). A `Game_Wait_SN` that arrives before then finds no room page. The failure state matches this, but I never saw the race itself, so treat it as a candidate.
- What worked: delaying `Game_Wait_SN` by 1000 ms for players who come straight from the lobby. In a scripted test with freshly started clients, 5 of 8 joins failed without the delay and 0 of 8 with it. The 1000 ms is a value that worked, not a measured minimum. Three delayed joins still took about 10 s to travel instead of about 1 s; I don't know why.

### 3.3 Mode notes
- **Sudden death (one life per round):** the stock UnrealScript lets a joiner spawn at once in the running round: in `ZBase/DefaultGameInfo.uc:628-641`, `Login` only checks `QuaterEnd` / `RoundEnd`.
- **PvE:** same sequence. Doors the host had already opened stayed closed for a PvE joiner. My reading is that the door state lives in the stock stage scripts and is not sent to a player who connects late; fixing it needs client-side changes, not a packet.

## 4. Host change: the host leaves a running battle

What my implementation does in PvP when the host leaves or drops mid-battle and at least one player remains. The new host is the remaining player who joined the room earliest.

| # | Packet | To | Why |
|---|---|---|---|
| 1 | `HostChange_SN 0x00420121`, empty body | every remaining player **including the new host** | Handler `0x107d5a00` reads no body. On a client (`GIsClient`) it sets `this+9 = 1` (`0x107d5a69`) and calls `Game_Host_Leave`. That flag sends the next two packets down their "again" branches, so this has to come first. |
| 2 | `Ready_Host_SQ 0x00420113` | new host | With the flag set it runs `Game_Ready_Again` (`0x1072ce30`): <code>[this+0xfac] &#124;= 1</code> (now host), sends `Ready_Host_CA` (result 0 and its port, or `0xFFFFFFFF` if it has no listen object), then calls `[vtable+0xa4]` to listen. |
| 3 | `Ready_Host_SN 0x00420115` (new host's address + the port from its CA) | the other players still in the battle | With their flag set they travel to the new host. I do not send `Ready_Success_SN` here. The new host started its next round without it. |
| 4 | `Leave_SN 0x00420133`, body u16 UserIndex of the old host | every remaining player | `HostChange_SN` does not touch the player list. Only the `Leave_SN` handler (`0x107d8390`) removes a record: `Game_User_Delete 0x107342e0` + `Game_Item_Delete 0x107344f0`, when the index is not the player's own. Without it the old host stays on the in-battle Tab list. |
| 5 | `User_Master_SN 0x00220319`: +0x00 u16 the new host's UserIndex, +0x02 u32 its room state (playing) | every remaining player | The "M" mark on the Tab scoreboard comes from `MasterUserIndex`, and its only writer is `Room_Master_Set 0x10718e70`, called from this packet's handler (`0x107ead50`). The room dispatcher is active in scene 6 too (`Check 0x107e9eb0`: scene 5 or 6). Without it the M stays on the old host. |

- Tested in-game (two clients on one PC, sudden death): after step 2 the new host sent `Ready_Host_CA`, `Battle_Success_CN 0x00420117`, `BeginRound_CN` and `ChangeSlot_CN`, and play went on. The stale Tab entry and the stale M mark were both seen in-game before I added steps 4 and 5.
- **Mech picks:** `ChangeSlot_SN 0x00230102` normally goes only to the player who picked. The other clients keep the slot from that player's `Game_User_SN` record (+0x10, the lobby pick). After a host change, the new host then spawned other players with their lobby mech. I now send `ChangeSlot_SN` to everyone in the battle.
- **Only the new host left at a round boundary:** in a two-player sudden-death match, after a drawn round the new host's timer stopped at 03:00 and no next round started (tested in-game). UnrealScript reading of why: the new host's game starts through `ReplicationFromGRI_BD` (`ZGame/ZDeathMatch.uc:313` calls `StartMatch()` directly), so `NumPlayers` is never raised for its own player; `NumPlayers++` is only in `Login` (`ZBase/DefaultGameInfo.uc:587`, `Engine/GameInfo.uc:1250`) and `BecomeActivePlayer` (`Engine/PlayerController.uc:5866`). At the round end `PendingMatch`'s timer returns while `NumPlayers == 0` (`ZBase/DefaultGameInfo.uc:122`, timer at `:141-158`), so `StartMatch` and `BeginRound_CN` never come. A player who rejoins that host goes through `Login`, which should unblock it (not tested). Nothing the server can send reaches those paths. My implementation ends such a match as a draw without rewards when the new host is the only one left and no `BeginRound_CN` comes within 30 s.
- **PvE:** a host change cannot simply continue a PvE stage. `ZModePve.PostBeginPlay` (`ZModePve.uc:68-94`) on the new host does reset and start the next round when `Game_Master_Team() != 255`. But doors, AI spawn points, timers, round respawn spots, checkpoints, bombs, cutscenes and turret start points are registered in the original host's `PostBeginPlay` only, and the AI controllers exist only on the old host. Continuing needs client-side changes (UnrealScript reading). I also saw a PvE match where, after the host dropped and the server handed over, the new host sent no further `Campaign_CN` / `Timeout_CN` at all. Make sure such a match can still end.

## 5. Leaving and the end of a battle

### 5.1 Leaving
- **ESC → leave in battle** sends `0x00222131`. I answer `0x00222132` with u16 0 + u32 0; the client goes back to the room page and stays a member of the room. Tell the others with `Leave_SN 0x00420133` (body u16 UserIndex, section 4 step 4).
- **The client kicks an idle guest by itself.** The check runs only on a guest (`NM_CLIENT`, `ZBase/DefaultPlayerController.uc:2003`, check at `:2005-2049`): `Level.TimeSeconds > LastInputTime_BD + InputCheckKickTime_BD`, with `InputCheckKickTime_BD = 120.0` from the package defaults (warnings at 30, 15 and ≤10 s left). Note that this is **game** time. When it fires, the client sends `0x00222131` every tick until it is out, then sends the room `Leave_CQ 0x00220234` by itself and ends up in the lobby. The server just sees a leave.
- **Expect floods of `0x00222131`.** With the stock frame cap a guest runs at about 90 fps, and I saw 5–6 copies. When the cap is removed (`MaxClientFrameRate=0`: in `GetMaxTickRate`, Engine.dll `0x10457ffa`–`0x1045804c`, a cap of 0 comes back as 0 and the caller does not sleep), a minimised guest ran about 20,000 ticks per second, and its game clock ran about 10× real time because `ULevel::Tick` floors `DeltaSeconds` at 0.0005 (Engine.dll `0x10484a4e`). Then the idle kick fires after roughly 12 real seconds in the background, and the leave packet comes 10,000–20,000 times a second. Handle only the first one per player per battle. If every copy triggers a `Leave_SN` to every other player, the server multiplies the flood.
- Room page (DLL reading, not tested in-game): the room has a 60 s idle timer (float 60.0 at `0x10833a30`). When it runs out, only the room master's client acts (`Room_Master_Check`, `0x107efea5`): it calls `Leave_Timeout_CQ` (`0x107efd30`), which sends the same `0x00220234` (frame 0x10, zero body) as the Back button. A host who sits on the result page for 60 s without moving the mouse leaves the room.

### 5.2 PvP end
- **Time up:** the first `Timeout_CN 0x00230111` after the host's countdown reaches zero (section 2). Send `User_Score_SN 0x00222221` first, then `EndGame_SN 0x00222213`. `EndGame_SN` body+0 is WinTeamIndex: red 0, blue 1, **draw 2** (`ZPage_GameResult.uc:342-352`). Tested in-game: both players went to the result page and back to the room. The win banner and a blue win were not captured; a draw was checked on the server side only.
- **Kill goal:** `Game_Info_SN 0x00222111` body+0x16 u16 is the kill goal (stored at `this+0xfd8`). The client shows it in the HUD's goal box, and the host's listen URL carries it as `GoalScore`. But when the host's game reaches it, `CheckScore` calls `DefaultGameInfo.EndGame` (`ZBase/DefaultGameInfo.uc:395-405`), which does not call `Super` and does nothing. **The server has to end the match** when a team's kills reach the goal (same `User_Score_SN` + `EndGame_SN`). Tested in-game with a goal value set by a debug command.
- `EndRound_SN 0x00222211` (round-based modes): the handler reads the round wins at +0x04 / +0x12 (`0x107d7ac5` / `0x107d7b69`). Checked in my test log only; HUD display not checked.
- `User_Score_SN 0x00222221` layout (handler thunk `0x107051b9` → `0x107ece60`): header WinTeamIndex / Rank / Score at +0x00 / +0x02 / +0x04, team records at +0x08 / +0x16, user count at +0x24, then one row per player from +0x25, stride 0x3A, UserIndex at row+0x00. It can arrive before `EndGame_SN`: the room dispatcher accepts it in scene 5 or 6 (`ZDispatchRoom::Check`, thunk `0x1070966a` → `0x107e9eb0`). The three exp / point sub-fields were not checked.

### 5.3 PvE end
- After a successful `Campaign_CN 0x00230139`, send `EndRound_SN 0x00222211` while rounds remain: 30 bytes, WinTeamIndex 0, team indexes 0 / 1, scores 0. Send `EndGame_SN 0x00222213` only after the last round (`MapInfo.Round`). Tested in-game through 5 rounds.
- Result score: see section 7 (combined score = Exp × 5).

### 5.4 After the end
- Put the room back into its lobby state and clear everyone's ready flag. I once left a room marked "playing" after a time-up end, and a later room leave was then treated as an in-battle host change.
- Ignore `Death_CN` that arrives after the end. Clients keep sending it for a short while, and counting it changes the result.

## 6. Which battle SNs are safe to send to guests

Several SN handlers end in a GameInfo event, which a guest doesn't have, so it is fair to ask whether sending them to a guest is safe. I checked four of them against the DLL. **All four are safe on the paths the client actually takes.**

| Packet | Why it is safe | Evidence |
|---|---|---|
| `Death_SN 0x00230124` | The GameInfo part is wrapped by `Game_Host_Check 0x1071a560` (`return *(this+0xfac) & 1`), which is false on a guest (`0x1072e208`). The guest path `eventTreatKillMSG_UJ` (`0x1072e1d6`) null-checks every pointer. | DLL: `0x107db912` → `Game_Action_Death 0x1072e120`. Guest client logs from 9 matches show no `ScriptWarning` / `Accessed None`. |
| `EndRound_SN 0x00222211` | `Game_End_Round 0x1072e310` has no host gate, but it calls `[Level vtable]+0xb4` = `ULevel::EndRound_BD` (`Engine.dll 0x1047ab70`), which reads `LevelInfo+0x630` (GameInfo) and null-checks it. | DLL: vtable `??_7ULevel@@6BUObject@@@` at `Engine.dll 0x10691af8`; `+0xa0` = `ULevel::Listen` (`Engine.dll 0x1047a5e0`) cross-checks the slot numbering. |
| `User_Score_SN 0x00222221` | The whole function `0x107ece60`–`0x107ed15f` writes only `UZNetwork_DJ` fields. It never touches Level and makes no object vtable call. | DLL |
| `EndGame_SN 0x00222213` | `0x107d806a` branches on `GIsClient`. Host and guest both have `GIsClient != 0`, so both take `Game_End_Battle` → `Community_Chat_Clear` → `Event_Call` → `Scene_Change`, which only touch their own state, with null checks. The only Level-vtable path, `Dedi_End 0x10716e90`, returns at once when `GIsClient != 0`. | DLL |
| Still open | I have not found the consumer of the `Event_Call` queue (`this+0x3cc`). It is the one theoretical path to GameInfo that I have not traced. | — |

Between rounds: I send `BeginRound_SN 0x00230152` to everyone in the battle every time the host sends `BeginRound_CN 0x00230151`. Guests then start each new round together with the host.

---

## 7. Unverified, and one observation

### 7.1 Unverified (check before building on these)
- **All battle CNs arrive on the host's connection.** I checked three (`BeginRound_CN`, `ChangeSlot_CN`, `Respawn_CN`) in one run (section 2).
- **`0x00420132` from the host means "this player has arrived".** It names the joiner and comes about a second after the joiner's `Ready_Success_SN` (section 3). I only log it; name and full layout unknown.
- **Why players coming straight from the lobby get stuck** (section 3.2): the queued `NETWORK_GOTO_ROOM` is a candidate mechanism; the delay that fixes it is empirical. Three slow (about 10 s) delayed joins are unexplained.
- **Lone new host stall** (section 4): the `NumPlayers` explanation is UnrealScript reading; a rejoin unblocking it is not tested.
- **The `Event_Call` queue consumer** (section 6) is not traced.
- **Room-page 60 s idle leave** (section 5.1): DLL reading only.
- **End banners** (section 5.2): the win banner and a blue win were not captured on screen.

### 7.2 Observation: the PvE result score equals the server's Exp × 5
- **What the code does (DLL).** `Game_User_Battle_Set`, `0x1072d764`–`0x1072d779`: when `[this+0xfcc] == 9` it takes `Exp × 5` (`lea eax, [edx+edx*4]`), otherwise `Exp × 1`, and writes +0x48 = that − (+0x50) − (+0x4c). `Game_User_Mission_Set` does the same at `0x1072d9b1` for +0x50 = that − (+0x4c) − (+0x48). I read +0x48 / +0x4c / +0x50 as ScoreBattle / ScoreAssist / ScoreMission; the result page shows kill score = ScoreBattle + ScoreAssist and mission score = ScoreMission. So if both functions see the same Exp and the other fields do not change in between, the three fields sum to Exp × 5 in PvE, whichever runs last.
- **Why it is not confirmed.** Static reading only, no live capture of the values. `[this+0xfcc] == 9` meaning PvE rests on my mode mapping, and the field names are my mapping too. The UnrealScript line I checked for the field mapping (`ZPage_GameResult.uc:425`) is on the PvP result page; the PvE page is `ZPage_PveResult`.
- **Related (DLL).** In PvE the client does not report target health or remaining time, and an AI kill's `Death_CN` carries only one of 6 categories, no unit ID (`execGame_Campaign_Destroy`, `0x1071cf39`–`0x1071cf87`). So per-enemy points cannot be rebuilt exactly from that CN.
