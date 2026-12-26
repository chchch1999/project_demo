# APA table tool

Turns R model output into APA-style Word tables, then checks every cell against the original output.

![Example table](example/preview.png)

**All example data is made up.** The customers, stores and numbers are fictional and do not come from a real study or a fitted model.

## Why I made it
Copying regression results into Word by hand is slow, and mistakes are hard to spot. I used this workflow to produce and check 126 tables for a research project.

## What it does
1. **Build** (`build_tables.js`): reads the printed output of `glmmTMB` and `fixest` models and writes formatted Word tables.
2. **Check the numbers** (`verify_tables.py`): reads the R output again with separate code and compares every cell, including rounding and row labels.
3. **Check the highlighting** (`check_significance.py`): confirms that bold and grey cells match the unrounded p-values. A p-value that would round to .050 gets extra decimals.

If a number is wrong, the check stops and shows the row:

```
Table 1, row 5:
  expected ['App user', '0.21', '0.05', '4.44', '< .001']
  found    ['App user', '0.21', '0.05', '4.54', '< .001']
```

## Try it
Needs Node.js and Python 3.

```bash
npm install
pip install -r requirements.txt
bash run_demo.sh
```

The result is `example/example_tables.docx`. To use your own models, save the R output as a text file and describe the tables in a file like `example/config.json`.

## Limits
- Supports `glmmTMB` and `fixest` (Poisson) summaries only.
- Checks that the tables match the R output, not whether the model itself is right.

## How it was made
I designed the workflow and the checking rules, and developed the code with help from Claude.
