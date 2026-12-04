"""Resource and command limits for the LaTeX report compiler."""
from __future__ import annotations

MAX_SOURCE_JSON_BYTES = 24 * 1024 * 1024
MAX_TEX_BYTES = 24 * 1024 * 1024
MAX_ASSET_BYTES = 24 * 1024 * 1024
MAX_ASSET_COUNT = 512
MAX_VECTOR_ASSET_COUNT = 128
MAX_SVG_BYTES = 8 * 1024 * 1024
MAX_SOURCE_FIGURE_PIXELS = 50_000_000
PROCESS_TIMEOUT_SECONDS = 90
SVG_TIMEOUT_SECONDS = 15
SVG_CONCURRENCY = 4
LATEX_PASSES = 2
TOTAL_RENDER_TIMEOUT_SECONDS = 240
PDF_LOCK_TIMEOUT_SECONDS = TOTAL_RENDER_TIMEOUT_SECONDS + 120
VERSION_PROBE_TIMEOUT_SECONDS = 5
MAX_VERSION_OUTPUT_BYTES = 64 * 1024
PANDOC_API_VERSION = [1, 23, 1]
SAFE_MATH_COMMANDS = frozenset(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi "
    "rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma "
    "Upsilon Phi Psi Omega forall exists neg lnot land lor top bot emptyset varnothing in notin ni subset "
    "subseteq supset supseteq cup cap setminus times cdot ast star circ pm mp div plusminus le leq ge geq "
    "neq ne equiv sim simeq approx propto cong parallel perp implies iff to mapsto rightarrow leftarrow "
    "leftrightarrow Rightarrow Leftarrow Leftrightarrow longrightarrow longleftarrow Longrightarrow "
    "Longleftarrow longleftrightarrow begin end "
    "sum prod coprod int iint iiint oint lim limsup liminf sup inf max min argmin argmax det gcd lcm "
    "sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp deg dim ker Pr mod pmod "
    "sqrt frac dfrac tfrac binom dbinom tbinom overline underline bar hat widehat tilde widetilde vec "
    "dot ddot acute grave check breve mathrm mathbf mathit mathsf mathtt mathcal mathbb mathfrak "
    "boldsymbol operatorname text textrm textbf textit textsf texttt left right big Big bigg Bigg biggl "
    "Biggl biggr Biggr lvert rvert lVert rVert langle rangle lceil rceil lfloor rfloor "
    "quad qquad enspace thinspace hspace phantom vphantom smash mathop limits nolimits displaystyle "
    "textstyle scriptstyle scriptscriptstyle cases aligned alignedat gathered matrix pmatrix bmatrix Bmatrix "
    "vmatrix Vmatrix".split()
)
SAFE_MATH_SYMBOL_COMMANDS = frozenset({"\\", "{", "}", "_", ",", ";", "!", " ", "&"})
SAFE_MATH_ENVIRONMENTS = frozenset({
    "aligned", "alignedat", "gathered", "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "cases",
})
