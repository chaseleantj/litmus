# Should Litmus score sentences instead of whole texts?

No. Scoring the whole text separates my writing from AI writing better than any way of scoring its sentences and combining them.

Litmus embeds a text once and projects that one embedding onto a category's learned direction. The obvious alternative is to split the text into sentences, score each one, and combine the scores. That could be useful for two reasons. It would show which parts of a text read as AI, and a clever way of combining sentences might separate the two kinds of writing better than one embedding does. This experiment tested the second idea.

The experiment ran before Litmus had categories, on pairs that are now in the personal `chat`, `docs` and `captions` categories. It also ran before the current -1 to +1 scale. Most results below only depend on how texts rank against each other, so the rescale doesn't change them. The one number in the old raw units is marked as such.

## Setup

- **Data**: the 16 AI/human pairs in the library at the time. That is 32 texts and 149 sentences, with a median of 4 sentences per text and at most 20.
- **Model**: `text-embedding-3-small` at 1536 dimensions, the same model and size Litmus uses.
- **Leave-one-pair-out**: each pair is held out in turn. The direction is learned from the other 15 pairs, the same way Litmus learns it, and the two held-out texts are scored. A held-out pair never helps learn its own direction.
- **Splitting**: texts are split after sentence punctuation. Fragments under 15 characters are merged into their neighbour, because very short fragments embed unstably.

The held-out scores are compared with four measures:

- **AUC**: the chance that a random human text scores higher than a random AI text. Its 95% CI is bootstrapped over pairs.
- **d'**: how far apart the two groups of scores are, in standard deviations.
- **Paired accuracy**: how often a pair's human version scores higher than its own AI draft.
- **Gains and losses**: there are 256 human-against-AI comparisons. These count how many a method gets right that whole-text scoring got wrong, and the reverse, with a sign test on them.

There are two ways to get a direction for sentences, so both were tried:

- **Document direction**: the direction Litmus already learns from whole texts. Only what gets projected changes.
- **Sentence direction**: the average human sentence minus the average AI sentence, over the training pairs.

## Results: no way of combining sentences does better

Each of 19 ways of combining sentence scores was tried with both directions, giving 38 methods. The table shows a selection.

| Method | AUC | 95% CI | d' | Paired acc. | Gains/losses | Sign test p |
| --- | --- | --- | --- | --- | --- | --- |
| **Whole text (what Litmus does)** | **0.926** | 0.86–0.99 | 2.05 | 100% | – | – |
| Document direction, most extreme half | 0.918 | 0.84–0.99 | 1.95 | 100% | +5/−7 | 0.77 |
| Document direction, rank-weighted | 0.898 | 0.82–0.98 | 1.72 | 100% | +3/−10 | 0.09 |
| Document direction, 3 most extreme | 0.895 | 0.80–0.98 | 1.81 | 94% | +3/−11 | 0.06 |
| Document direction, weighted by \|score\| | 0.887 | 0.81–0.97 | 1.72 | 100% | +2/−12 | 0.01 |
| Document direction, mean | 0.871 | 0.76–0.96 | 1.64 | 94% | +3/−17 | 0.003 |
| Document direction, trimmed mean | 0.871 | 0.76–0.96 | 1.67 | 94% | +3/−17 | 0.003 |
| Document direction, median | 0.867 | 0.75–0.96 | 1.47 | 94% | +6/−21 | 0.006 |
| Document direction, lowest sentence | 0.850 | 0.76–0.95 | 1.43 | 94% | +4/−24 | <0.001 |
| Document direction, weighted by length | 0.836 | 0.73–0.95 | 1.47 | 94% | +3/−26 | <0.001 |
| Document direction, most extreme sentence | 0.785 | 0.69–0.90 | 1.01 | 94% | +5/−41 | <0.001 |
| Sentence direction, best (softmax, T=0.1) | 0.852 | 0.77–0.96 | 1.36 | 100% | +6/−25 | 0.001 |
| Sentence direction, worst (highest sentence) | 0.758 | 0.63–0.89 | 0.92 | 81% | +4/−47 | <0.001 |

- **Nothing beats the whole text.** The best sentence method ties it, and loses more comparisons than it gains. 33 of the 38 methods are significantly worse. The tie was also the best of 38 tries on the same 16 pairs, so it looks better than it really is.
- **A plain mean loses accuracy.** It drops the AUC by 0.055, with 3 gains and 17 losses (p = 0.003).
- **Weighting by length is the worst weighting.** Short, punchy sentences carry a lot of the voice, and length weighting turns them down.
- **Judging a text by one sentence fails.** Taking the lowest, highest or most extreme sentence gives the weakest results. A text is not "only as human as its worst line".
- **A direction learned from sentences is worse** than the whole-text direction: 0.852 against 0.918 at best. Averages over many sentences are a blurrier target than the step from each AI draft to its own rewrite.
- **Whole-text scoring pulls further ahead on longer texts.** On the 9 pairs where both versions have 3 or more sentences, so splitting actually changes something, it reaches 0.963 against 0.926.

An earlier run of the same test on an older set of 10 pairs came to the same verdict, against a whole-text AUC of 0.820. So the result is not a quirk of one dataset.

## Why a sentence is a poor stand-in for its text

|  | Pearson r | 95% CI | Spearman ρ | R² |
| --- | --- | --- | --- | --- |
| A sentence's score against its text's score | +0.596 | +0.48 to +0.69 | +0.574 | 0.36 |
| A text's mean sentence score against its score | +0.926 | +0.85 to +0.96 | +0.912 | 0.86 |

- **Sentences in the same text disagree a lot.** 55% of the variance in sentence scores is within texts, not between them. The mean standard deviation within a text is 0.060 in the old raw units, about the size of the whole gap between human and AI texts. So a single sentence sits about as far from its own text as the two kinds of writing sit from each other.
- **Most texts contain sentences that read as the wrong kind.** A sentence lands on the same side of the midpoint between AI and human as its text 75% of the time. Only 7 of the 27 texts with more than one sentence have all their sentences on the same side.
- **The direction isn't measuring length.** A sentence's score and its length correlate at r = −0.055, which is why weighting by length had nothing to gain.

If you plot each sentence's score against its text's score, every text becomes a vertical stack of points, often tall enough to cross the midpoint even when the texts themselves separate cleanly. Replacing each stack with its mean puts the points almost on the diagonal.

So single sentences are noisy (R² = 0.36), and averaging them cancels most of that noise, almost recovering the whole-text score (R² = 0.86). But almost is the best it can do. Combining sentences can at most rebuild the number one whole-text embedding already gives, and it loses 14% of it on the way. What it loses is what happens across sentences: rhythm, transitions, and how sentence length varies. The whole-text embedding keeps this, and splitting throws it away. That is why the AUC drops from 0.926 to 0.871 for the mean.

## Caveats

- With 16 pairs, one flipped comparison moves the AUC by 0.004, so AUC gaps under about 0.02 mean nothing.
- The sign test treats the 256 comparisons as independent, but each text appears in 16 of them, so its p-values are too small. Even so, no sentence method came out better than the whole text.
- Every number here is for one embedding model at one size. [local-embeddings.md](local-embeddings.md) compares other models.
