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
| 4 | "This is the trade view…" | **Today**: the five-part table |
| 5 | "Take this Brennick mount…" | Click **AMB-240** → **CUSMA content**: the value bar, 74.3% / 71.3%, the Bayline gusset row (**▸ Proof** in its Evidence column) |
| 6 | "Contradictions…" | **Contradictions** → "Found by the AI": the 2nd card, "AMB-240 certified CUSMA criterion B despite…" → **▸ Details** |
| 7 | "The same evidence fills the EU passport…" | **Product passport** → the "Origin & country where metal was cast" field → **▸ Proof** → click the **D054** chip (the French mill certificate opens on "Coulée aux Émirats arabes unis") → scan the QR code with your phone → tap **Français** |
| 8 | "Brennick's buyer signs in…" | Customer window: **Ask for an origin statement** on AMB-240 → admin **Customer portal**: reply, attach `D122`, publish **Under review** → reload the customer window |
| 9 | "Prove an input once…" | Last slide |

**Optional, for a technical judge (20 s):** with Claude Code connected to the buyer endpoint (command in README), ask
"Does BMH-IM-5120 qualify under CUSMA?" The agent answers with Avonbrook's published "Under review" statement.

## Likely judge questions

- **"Is the CUSMA number a legal determination?"** No. It's an estimate with the math shown line by line, for a customs broker. Unproven inputs count against you on purpose.
- **"Can the customer see your internal findings?"** No. A customer account is blocked from every page and API except its own portal. Try it with Demo customer.
- **"What if the AI makes something up?"** Every quote is matched against the source text by software, and nothing is published until a person approves it.
- **"What does it cost to run?"** About 50 cents of AI credits for the whole data room (GLM-5.3 on Spur, hosted in Canada); hosting is about 20 cents a day.

**After judging:** `fly secrets set SFR_DEMO_BUTTONS=0 --app shopfloor-trade` removes the demo buttons.
