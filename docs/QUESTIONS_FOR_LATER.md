# Questions for later

Business and legal questions for Disha. None of them stops the build. The user will ask Disha and answer them as
the product takes shape. Claude adds questions here instead of asking them in chat (docs/ANSWERS.md, row 86), and
moves each one to [ANSWERS.md](ANSWERS.md) once it is answered. Technical questions are in
[DECISIONS.md](DECISIONS.md), "Open questions".

"What we do now" is what the code does until there is an answer.

## Colleges and customers

| # | Question | What we do now |
|---|---|---|
| 1 | Were the partner colleges promised a discount, or a share of the sales? | The college code is saved with each plan purchase. It changes no price |
| 2 | Which codes do the colleges use? | Any code of 2 to 20 letters, numbers or hyphens is accepted |
| 3 | Will students under 18 use it? India's DPDP Act treats them as children and asks for a parent's consent | No age check |

## Prices and plans

| # | Question | What we do now |
|---|---|---|
| 4 | Are all prices and counts in the plan table final? | Shown as "Draft" |
| 5 | Pro yearly: is "1 month free" 13 months of use for the yearly price? | Yes, 13 months |
| 6 | What does Free keep from "Included in every paid plan"? | Business memory works on Free |
| 7 | How do 3 or 5 people share one Pro account? | One person per account |
| 8 | What exactly is a deep research run? (Quick tasks were removed on 2026-12-25.) | Counted, but not usable yet |

## Payments

| # | Question | What we do now |
|---|---|---|
| 9 | Refund policy: when, how much, and does a refund end the plan? | Refunds are made by hand in Razorpay. The plan keeps running |
| 10 | Whose name, bank account and business papers go on the Razorpay account? Live payments need them | Test mode only |
| 11 | Is GST charged, and does the founder need an invoice from us? | Prices are charged as shown. We make no invoice |
| 12 | How long must payment records be kept after someone deletes their account? (ask an accountant) | Kept, without the person |

## Legal and launch

| # | Question | What we do now |
|---|---|---|
| 13 | Should the consent screen mention the 30-day deletion, and that sign-in data and AI processing are outside India? | Not mentioned. A change makes every founder accept again |
| 14 | What is the Topmate link for consultant calls, and which phone number and email are shown? | No link yet |
| 15 | May encrypted backups of client data be stored outside India, if only we have the key? (ask a lawyer) | No. They stay on our Oracle accounts in India |

## Paid models

| # | Question | What we do now |
|---|---|---|
| 16 | Whose AWS account and bank account pay for Bedrock? AWS India bills in rupees each month, paid by UPI AutoPay from that bank account (ANSWERS 136) | No AWS account yet. Paid plans' boards answer "not available" |
| 17 | Is GST due on AI services bought from abroad (reverse charge), and how are the card's currency fees recorded? (ask an accountant) | No paid models |
| 18 | Is Disha a registered company, and is it DPIIT-recognised? Startup credit programmes (AWS Activate, Google for Startups) ask for this and can pay for paid models for a while | Not applied to any programme |
| 19 | Students of the partner colleges pay ₹5,000 each: what do they get (which plan, for how long, which models), and is GST included? | No ₹5,000 plan in the app, by the user's choice (ANSWERS 134) |
| 20 | Do these students pay inside the app (Razorpay) or to Disha or the college directly? If directly, how do we know which students paid? | They pay Disha outside the app (ANSWERS 134). Only an in-app Razorpay payment starts a plan, so how these students get access is still open |
| 21 | Will the colleges share student lists with Disha? If yes, under what agreement (DPDP Act)? | No lists are taken |
| 22 | The plan cards named GPT-6 Sol, Sonnet 5.5 and GPT-6.1 Terra; with India-only Bedrock the paid plans run on Claude Sonnet 5 (Pro's Strategist on Opus 5). Is that fine for the plan text and marketing? | Paid plans use Claude Sonnet 5 and Opus 5 (docs/BOARD.md) |
| 26 | Pro's "unlimited standard" sessions (Claude Haiku 4.5, after the 50 premium ones) are capped only by fair use, 10 a day. A founder who used the full limit every day at the full token budget could cost about ₹4,400 a month against ₹2,999 paid. Should standard sessions have a lower daily limit, for example 3? | 10 a day, the same as all board sessions (ANSWERS 143) |

## Founder website

| # | Question | What we do now |
|---|---|---|
| 23 | What is the text of the privacy policy and the terms of use? Razorpay and the consent screen need both on public pages. | No privacy or terms pages yet; Claude does not write legal text |
| 24 | Which web address does the app use: a subdomain of Disha's site (for example app.<Disha's domain>), or a new domain? Does it replace the prototype site? | Runs on localhost only |
| 25 | Does Disha have a logo or brand colours the app should use? | A black square with "D" and the Swiss black and white style |
