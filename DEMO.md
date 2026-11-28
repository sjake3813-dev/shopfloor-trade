# ShopFloor Trade: 2–3 minute demo script (Track A)

**Live app:** https://shopfloor-trade.fly.dev · press **Demo admin** on the sign-in page (no password).
Open a private window on the same address and press **Demo customer** (Brennick's buyer).
Set "Reviewing as" (top right) to Teresa Lindgren.

The voiceover is `VOICEOVER.txt` (one paragraph per screen). Cards show only the headline; press **▸ Details** (or **▸ Proof**) to show the proof chips.

| # | Voiceover starts with… | On screen |
|---|---|---|
| 1 | "Hi, I'm Jacob…" | Slide 1 (cover) |
| 2 | "Avonbrook Precision Works is…" | Slide 3 (the messy data room), or scroll the **Evidence room** |
| 3 | "ShopFloor Trade reads that folder…" | Slide 4 (how it works), or **Data control** |
| 4 | "This is the trade view…" | **Today**: the four money tiles (C$280k, C$82k, C$21,900, C$346.95), then the **Ready to ship** column in the parts table |
| 5 | "Take this Brennick mount…" | Click the **AMB-240** row → **CUSMA content**: the ready-to-ship meter (15) and its three bars → **▸ What's open** → point at the red "C$30.41 a part has no proof of origin: C$18,246 a year" line |
| 6 | "Now tariffs…" | Scroll to **U.S. tariffs**: the red line "A CUSMA certificate does not remove Section 338's 50%" → click the **D026** chip (Marcus's "we're exempt" email) → the two codes, 8431.39 vs 7326.90 → **April reply to Brennick: 4 to fix** → the "If Brennick's volume halves: C$71,400 a year" line |
| 7 | "The same evidence fills the EU passport…" | **Product passport** → the "Origin & country where metal was cast" field → **▸ Proof** → click the **D054** chip (the French mill certificate opens on "Coulée aux Émirats arabes unis") → scan the QR code with your phone → tap **Français** |
| 8 | "Brennick's buyer signs in…" | Customer window: **Ask for an origin statement** on AMB-240 → admin **Customer portal**: reply, attach `D122`, publish **Under review** → reload the customer window → back in admin, **Today**: the AMB-240 meter has moved from 15 to 25 |
| 9 | "Prove an input once…" | Last slide |

About 400 words: roughly 2 minutes 40 seconds at a calm pace, so keep the clicks brisk to stay under 3 minutes.

**Before recording:** don't publish anything to Brennick beforehand, or the AMB-240 meter won't read 15 at step 5. After a practice run, reset it in **Customer portal** → **Withdraw** on AMB-240.

**Optional, for a technical judge (20 s):** with Claude Code connected to the buyer endpoint (command in README), ask
"Does BMH-IM-5120 qualify under CUSMA?" The agent answers with Avonbrook's published "Under review" statement.

## Likely judge questions

- **"Is the CUSMA number a legal determination?"** No. It's an estimate with the math shown line by line, for a customs broker. Unproven inputs count against you on purpose.
- **"Can the customer see your internal findings?"** No. A customer account is blocked from every page and API except its own portal. Try it with Demo customer.
- **"What if the AI makes something up?"** Every quote is matched against the source text by software, and nothing is published until a person approves it.
- **"What does it cost to run?"** About 50 cents of AI credits for the whole data room (GLM-5.3 on Spur, hosted in Canada); hosting is about 20 cents a day.

**After judging:** `fly secrets set SFR_DEMO_BUTTONS=0 --app shopfloor-trade` removes the demo buttons.
