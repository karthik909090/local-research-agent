# All test results

Three sets of 8 questions, all run on 23 December 2026 with `llama3.1:8b` on a Windows laptop with an RTX 5050. Each question was asked once and nothing was rerun. Within a set, the code did not change.

"Supported" means that a cited sentence was compared with its page and the page says it. Claude, an AI model, did this, not a person. Every citation shown had already passed the code check.

The sets use different questions, so they do not show that one version is better than another.

| Set | Commit | Answered | Partly confirmed | No answer | Sentences supported |
|---|---|---|---|---|---|
| 1 | `cd274a2` | 7 | 1 | 0 | 30 of 34 |
| 2 | `ede7020` | 6 | 1 | 1 | 28 of 30 |
| 3 | `162750a` | 4 | 4 | 0 | 35 of 36 |

## Set 3, the current code

| Question | Result | Rounds | Pages | Supported |
|---|---|---|---|---|
| How do I get red wine out of a carpet? | Partly confirmed | 15 | 2 | 2 of 3 |
| Why do onions make you cry? | Partly confirmed | 15 | 3 | 6 of 6 |
| How often should I change my car's engine oil? | Partly confirmed | 15 | 2 | 1 of 1 |
| What is the difference between a virus and a bacterium? | Answered | 12 | 2 | 5 of 5 |
| How do I unclog a kitchen sink without chemicals? | Answered | 8 | 3 | 9 of 9 |
| When was the Eiffel Tower built, and how tall is it? | Partly confirmed | 15 | 3 | 2 of 2 |
| How long does an opened jar of mayonnaise last in the fridge? | Answered | 15 | 2 | 5 of 5 |
| Is it safe to reheat chicken more than once? | Answered | 11 | 2 | 5 of 5 |

- The four partly confirmed runs had drafts full of sentences without a source.
- The wine and Eiffel Tower answers kept only side details and did not answer the question.
- For mayonnaise, one of the two pages it opened was about a different food.
- It reported one disagreement, about chicken. It was false.

## Set 2

| Question | Result | Rounds | Pages | Supported |
|---|---|---|---|---|
| How do I get rid of fruit flies in the kitchen? | Answered | 15 | 4 | 4 of 5 |
| How much water should I drink a day? | No answer | 15 | 4 | none shown |
| Why do cats purr? | Answered | 11 | 3 | 5 of 5 |
| How do I fix a squeaky door? | Answered | 12 | 2 | 5 of 5 |
| What is the difference between a crocodile and an alligator? | Answered | 12 | 1 | 4 of 4 |
| How long should I boil an egg for a runny yolk? | Answered | 14 | 2 | 4 of 4 |
| When was the first email sent, and who sent it? | Partly confirmed | 11 | 3 | 3 of 3 |
| Is it better to stop charging a phone at 80 percent? | Answered | 12 | 2 | 3 of 4 |

- For water, it opened four pages, then repeated itself until the rounds ran out.
- The fruit fly answer cited a page for advice about fridges and recycling that is not on it.
- One phone sentence cited the wrong one of its two pages.

**Changed afterwards:** the word match went from 50% to 60%, and the model is now told to answer once it has read enough.

## Set 1

| Question | Result | Rounds | Pages | Supported |
|---|---|---|---|---|
| Why does cut avocado turn brown, and how do I slow it down? | Partly confirmed | 15 | 2 | 3 of 3 |
| How long can cooked rice stay in the fridge? | Answered | 12 | 1 | 4 of 4 |
| How do I stop my glasses fogging up? | Answered | 13 | 3 | 2 of 5 |
| What is the difference between baking soda and baking powder? | Answered | 12 | 2 | 5 of 5 |
| How often should I replace my toothbrush? | Answered | 12 | 3 | 4 of 4 |
| Why is the sky red at sunset? | Answered | 12 | 3 | 5 of 5 |
| How do I remove a stripped screw? | Answered | 9 | 3 | 3 of 4 |
| When did the London Underground open, and which line was first? | Answered | 7 | 3 | 4 of 4 |

- It reported five disagreements and all five were false.
- It missed a real one: it suggested shaving cream for glasses and cited a page that warns against it.
- It used an advert as a source for the glasses question.
- The London Underground answer never plainly named the first line.

**Changed afterwards:** each sentence is now compared with every opened page, and adverts are left out of search results.

## The picture

The basil question was run once with each of the three versions, because the picture has to show the current code. All three were answered, using 9, 15 and 13 rounds. The README shows the last one, and its page supports all 7 of its sentences.

None of these 27 runs tried to answer too early, so the orange "Not yet" message was only seen in the tests.
