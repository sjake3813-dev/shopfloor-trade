# ShopFloor Trade: video directions (Track A, 2–3 minutes)

**Voiceover:** `VOICEOVER.txt` is the spoken words only, ready to paste into ElevenLabs. It's timed to the screen recording of 29 November 2026 at 1:17 PM (2 minutes 44 seconds). That recording clicks through the app with no slides: Today, Review queue, Suppliers, Contradictions, CUSMA content, Product passport, Customer portal and Brennick's view, Crosswalks, Evidence room, and Data control. The table further down is the earlier plan that used slides.

What you need open:

- **The app:** https://shopfloor-trade.fly.dev. Press **Demo admin** on the sign-in page (no password).
- **A second, private window:** the same address, signed in with **Demo customer**. This is Brennick's buyer.
- **The deck:** the ShopFloor Trade presentation, for slides 1, 2, 4 and 9.
- **The script:** `VOICEOVER.txt`. Each paragraph goes with one row of the table below.

## Before you record (10 minutes)

1. **Browser.**
   - Use Chrome at about 1440 × 900, 100% zoom.
   - Close other tabs, and hide the bookmarks bar (Cmd+Shift+B).
2. **Sign in.**
   - Admin window: sign in with **Demo admin**, then set **Reviewing as** (top right) to **Teresa Lindgren**.
   - Private window (Cmd+Shift+N): sign in with **Demo customer**.
3. **Check AMB-240 is fresh.**
   - Open **Customer portal** in the admin window.
   - If AMB-240 says anything was published, press **Withdraw** on it, so its card reads **15 out of 100** at step 5.
   - Don't publish anything to Brennick before recording.
4. **Have your phone ready** to scan the passport QR code at step 7. Test the scan once.
5. **Go to the start.** Open **Today** in the admin window and scroll to the top.
6. **Recorder.**
   - Record the browser window only (QuickTime: File → New Screen Recording → pick the window), with your mic on.
   - Or record silently and read `VOICEOVER.txt` over it afterwards.
7. **Rehearse.** Read the script once out loud. It's about 400 words, roughly 2 minutes 40 seconds. Keep clicks brisk.

## Shot by shot

| # | Say (paragraph starts with…) | Do on screen | About |
|---|---|---|---|
| 1 | "Hi, I'm Jacob…" | Deck, **slide 1** (cover) | 0:08 |
| 2 | "Avonbrook Precision Works is…" | Deck, **slide 2** (three paperwork jobs). Optional: slide 3 (the data room) on "messy folder" | 0:18 |
| 3 | "ShopFloor Trade reads that folder…" | Deck, **slide 4** (how it works) | 0:15 |
| 4 | "This is the trade view…" | App, **Today**: the headline **None of the 5 parts is ready to ship yet**, then slowly scroll the five part cards. Rest on one card's ✗ lines and its **Next step** | 0:22 |
| 5 | "Take this Brennick mount…" | Click the **AMB-240** card. On **CUSMA content**, point at **15 out of 100**, then **74.3% of the C$238 price is North American**, then the red line **C$30.41 a part has no proof of origin: C$18,246 a year** | 0:20 |
| 6 | "Now tariffs…" | Scroll to **U.S. tariffs**: the red line **A CUSMA certificate does not remove Section 338's 50%**, the two codes **8431.39** and **7326.90**, then **April reply to Brennick: 4 to fix** and its ✗ lines, ending on **If Brennick's volume halves: C$71,400 a year** | 0:28 |
| 7 | "The same evidence fills the EU passport…" | **Product passport** → the **Origin & country where metal was cast** field (marked **conflict**) → **▸ Proof** → click the **D054** chip (the French mill certificate). Then scan the QR code with your phone and tap **Français** | 0:22 |
| 8 | "Brennick's buyer signs in…" | Private window: **Ask for an origin statement** on AMB-240. Admin window, **Customer portal**: reply, attach **D122**, publish **Under review**. Reload the private window to show the reply, then open admin **Today** to show AMB-240's score has gone up | 0:20 |
| 9 | "Prove a material once…" | Deck, **last slide** (slide 9) | 0:08 |

Tips:

- **Mouse.** Move it slowly, and rest it on the number you're saying.
- **Phone shot.** For the QR code in step 7, film it with a second phone, or skip the scan and open the public passport link shown on the page.
- **Optional shot for a technical judge (20 seconds).** With Claude Code connected to the buyer MCP endpoint (the command is in the README), ask *"Does BMH-IM-5120 qualify under CUSMA?"* The agent answers with Avonbrook's published "Under review" statement.

## After recording

1. **Reset AMB-240.** In **Customer portal**, press **Withdraw** on AMB-240 so the next run starts at 15.
2. **Upload.** Upload to YouTube as **Unlisted**, titled *ShopFloor Trade – K-Dub Hacks 2026 (Track A)*.
3. **Submit.** Paste the link into the README and the submission form.
4. **Check the video.** It's under 3 minutes, and no password or personal email is on screen.

## After judging

Run this to remove the demo buttons:

```bash
fly secrets set SFR_DEMO_BUTTONS=0 --app shopfloor-trade
```
