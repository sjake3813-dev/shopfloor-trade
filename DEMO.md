# ShopFloor Ready: 3-minute pitch and demo script

**Live app:** https://shopfloor-ready.fly.dev

| Sign in as | Username | Sees |
|---|---|---|
| Avonbrook staff | `admin` | Everything |
| Brennick's buyer | `customer` | Only Brennick's portal |

Passwords are kept out of this repo (see `PRIVATE-NOTES.md` on the presenter's machine).

Judges can also use the one-click **Demo admin** / **Demo customer** buttons on the sign-in page (no password; they can't change the AI key or privacy rules). The product passport (`/passport/AMB-230`) is public: no sign-in.

**After judging:** run `fly secrets set SFR_DEMO_BUTTONS=0 --app shopfloor-ready` to remove the buttons and sign out everyone who used them.

**Setup before you walk up:**
- Deck open on slide 1.
- Browser window 1: signed in as **admin**, on Today, with "Reviewing as" set to Teresa Lindgren.
- Browser window 2 (a private window, so the sign-ins don't clash): signed in as **customer**.
- Phone: signed in as admin on `/scan.html`, with a printed page from the data room to photograph (a supplier certificate works best).

**Backup:** every AI result is saved on the server and in `data/cache/`, so nothing in the demo waits on the AI except the phone scan. The local copy runs with no Wi-Fi at http://localhost:8077. If the laptop dies, present the deck alone; slide 6 carries the story.

---

## 0:00 – 0:45 · Slides 1–5 (the setup)

**Slide 1.** "I built ShopFloor Ready solo this weekend, as a case study for CODITECT. It turns Avonbrook's website and 191-file data room into ISO 9001 readiness and trade-ready product data."

**Slide 2.** "A 45-person shop faces three paperwork jobs at once: ISO 9001, CUSMA origin paperwork, and EU product passports."

**Slide 3.** "The data is messy on purpose: French invoices, photos with no text, three versions of the quality manual, and an HR file with home phone numbers that must never reach an AI."

**Slide 4.** "Everything is read on Avonbrook's own server. A privacy filter withholds private files. Rules check dates and money. A Canadian-hosted model reads across documents in small evidence packs. Software checks every quote. A person signs off."

**Slide 5.** Pause. "If it can't point to the page it came from, it doesn't go in."

## 0:45 – 2:30 · Live demo (slide 10 on screen as your checklist, or go straight to the browser)

1. **Today (15 s).** "Readiness dial, days to the Stage 1 audit, and these red tags: overdue gauges, a lapsed welding ticket. All rules, no AI, re-checked against today's date."
2. **Scan (15 s).** Photograph the page with your phone, tap **Send**. "It's read, filed in the evidence room and checked against the rules in seconds. The AI triage lands in the inbox in about a minute." Come back to it at the end if it's done.
3. **Contradictions (15 s).** Click the Alumarel certificate chip. "The supplier list says Alumarel's ISO certificate is valid. Their own French letter says it expired. Highlighted, right in the original."
4. **Readiness and rehearsal (25 s).** Open clause 9.3, Management review, and click **Rehearse this clause with the auditor**. Type "We held it on 25 June with Meg, Raj and Teresa" and press **Check my answer**. While it checks (about 20 seconds), click **Draft it** on the minutes template, then **Download as Word**. Back in the rehearsal: "The auditor says the meeting happened but there are no minutes: a major finding, with the records to prove it. And here's the draft that fixes it."
4b. **Coach (10 s, if time).** "111 days of work, 93 days left, and Teresa carries 54% of it. The coach says so plainly, and gives each person their next three tasks."
5. **CUSMA (15 s).** AMB-240. "This is the number Brennick's certificate depends on. Unproven inputs count against Avonbrook until someone proves them." Set one input to Canada, watch the number move, set it back.
6. **Customer portal (20 s).** Switch to the customer window. "This is Brennick's buyer. They see only their two parts." Click **Ask for an origin statement** on AMB-240 and send it. Back in admin, open **Customer portal**: reply, attach `D122` (the 2026 certificate), and publish AMB-240 as **Under review**. "Under review, because their old certificate says originating and our BOM disagrees. The honest answer goes out, signed." Reload the customer window: the reply and the file are there.
7. **Passport (5 s).** Scan the QR code on the Product passport page with your phone, tap **Français**. "Public page, approved fields only, in English or French."

**Optional, for the video or a technical judge (20 s):** in a terminal with Claude Code connected to the buyer endpoint (command in README), ask "Does BMH-IM-5120 qualify under CUSMA?" The agent calls `cusma_origin` and answers with Avonbrook's published "Under review" statement, who signed it and why. Then "Ask Avonbrook for the mill certificate for lot 26-0611": it appears in the admin Customer portal queue. "Brennick's agent gets answers, under Avonbrook's rules."

## 2:30 – 3:00 · Slides 11–12 (close)

**Slide 11.** "One person, one weekend, about 4,000 lines. Next: agents that keep the evidence fresh, more customers on the portal, and ISO 14001 from the same clause map."

**Slide 12.** "One folder in. Audit-ready and trade-ready out. Thank you."

---

## Likely judge questions

- **"What if the AI makes something up?"** Every quote is matched against the source text by software: ✓ found, ≈ mostly, ? not found. Nothing is used until a person approves it.
- **"Is the CUSMA number a legal determination?"** No. It's an estimate with the math shown line by line, for a customs broker. Unproven inputs count against you on purpose, and the customer only sees what a person publishes.
- **"Can the customer see your internal findings?"** No. A customer account is blocked from every page and API except its own portal. Try it: sign in as `customer` and go to `/#conflicts`.
- **"What does it cost to run?"** The AI analyses of the whole data room cost about 50 cents in model credits on Spur (GLM-5.3, hosted in Canada). Hosting is about 20 cents a day on Fly.io.
- **"Which track?"** One shared evidence core; the ISO module is Track B, the CUSMA, passport and customer portal are Track A. [Confirm with the organizers which entry counts.]
- **"Why rules and AI?"** Dates and dollars shouldn't be guessed. Rules catch them every time; the AI does the reading that needs judgment.

## Fill in before presenting

- Slides 1 and 12: your name, repo or demo link
- Slide 11: hours from kickoff
