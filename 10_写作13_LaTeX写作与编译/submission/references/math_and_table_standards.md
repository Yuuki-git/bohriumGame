# Mathematical Notation, Float & Scientific Table Standards

## 1. Mathematical Typography & Environment Rules

1. **Display Math Nesting**:
   - **Illegal**: Nesting `\begin{align}...\end{align}` or `\begin{gather}...\end{gather}` inside `\begin{equation}...\end{equation}` or `\[...\]`.
   - **Valid**:
     - Single equation number for a multi-line derivation:
       ```latex
       \begin{equation}
       \label{eq:objective}
       \begin{aligned}
         \mathcal{L}(\theta) &= \frac{1}{N}\sum_{i=1}^{N} \ell(f_\theta(x_i), y_i) + \lambda \|\theta\|_2^2 \\
                             &\le \mathcal{L}(\theta_0) - \eta \|\nabla \mathcal{L}(\theta_0)\|_2^2.
       \end{aligned}
       \end{equation}
       ```
     - Separate equation numbers per line: standalone `\begin{align}...\end{align}` (no outer `equation`).
2. **Upright Operators, Differentials & Physical Units**:
   - Multi-letter operators must be upright: `\exp`, `\log`, `\sin`, `\max`, `\min`, `\det`, or `\DeclareMathOperator*{\argmin}{arg\,min}`.
   - Differentials and constants: `\mathrm{d}x`, `\mathrm{e}^{-x}` (if convention specifies upright Euler constant), descriptive subscripts `x_{\mathrm{train}}` vs index subscripts `x_i`.
   - Physical units: separate value and upright unit with thin space `\,` (`12.5\,\mathrm{ms}`, `300\,\mathrm{K}`, `92.4\%`), or use `siunitx` (`\SI{12.5}{\milli\second}`).
3. **Delimiter Balancing**:
   - Every `\left(` / `\left[` / `\left\{` must have a matching `\right)` / `\right]` / `\right\}` within the **same alignment cell and line**. Across `&` or `\\`, use explicit sizing (`\bigl( ... \bigr)`, `\Bigl[ ... \Bigr]`) or `\left( ... \right. \\ \left. ... \right)`.
   - Never leave blank lines inside `equation`, `align`, `gather`, or `\[...\]`.

---

## 2. Float `\caption` and `\label` Ordering (Critical Rule)

In LaTeX, `\caption{...}` increments the `table` or `figure` counter (`\refstepcounter`).
- **WRONG** (`\ref{tab:main}` prints the surrounding **section** number!):
  ```latex
  \begin{table}[htbp]
    \label{tab:main}      % BUG: binds to section counter!
    \caption{Main results.}
  ```
- **CORRECT** (`\ref{tab:main}` prints the **table** number):
  ```latex
  \begin{table}[htbp]
    \centering
    \caption{Main experimental results across benchmarks.}
    \label{tab:main}
  ```

---

## 3. Scientific Three-Line Tables (`booktabs`) & Overflow Prevention

1. **Three-Line Structure**:
   - Use `\toprule`, `\midrule`, `\bottomrule` from `booktabs`; avoid vertical bars `|` unless mandated by a specific template.
2. **Column Parity & Special Characters**:
   - For a `{lccc}` table (4 columns), every data row must have `1 + count(&) + sum(\multicolumn{N} -> N-1) == 4`.
   - Escape `%`, `_`, `&`, `#` inside cells (`92.4\%`, `F_1` in `$F_1$` or `F\_1`, `A \& B`). An unescaped `%` (`92.4% & 0.91 \\`) comments out the rest of the row and corrupts the table!
3. **Wide Table Remedies (Without Abusive `\resizebox`)**:
   - Prefer `{\small \setlength{\tabcolsep}{4.5pt} ... }` or `\begin{tabularx}{\textwidth}{l X r r}`.
   - For multi-page tables, use `longtable` with `\endfirsthead` and `\endhead`.
   - **Avoid** `\resizebox{0.5\textwidth}{!}{...}`—shrinking below `0.65\textwidth` produces unreadable micro-text and is flagged by `audit_latex.py`.
