"""Ten photo-derived TikZ drafts. These are not model outputs or human approvals."""

from reference_labels import HEADER, FOOTER

# Crop coordinates refer to the original JPG, never to a resized preview.
SOURCES = [
    ("extra_line_midpoints", "중1_추가/기본도형_2.jpg", (220, 390, 940, 560), "점의 순서·중점·구간 표시"),
    ("extra_circle_chords", "중1_추가/기본도형_3.jpg", (270, 535, 855, 830), "두 원과 각각의 세 현"),
    ("extra_points_line", "중1_추가/기본도형_9.jpg", (285, 245, 815, 460), "점 P·Q와 직선 l"),
    ("extra_equilateral_connection", "중1_추가/기본도형_10.jpg", (690, 100, 1155, 450), "두 삼각형의 점·선 연결"),
    ("extra_equal_segments", "중1_추가/기본도형_11.jpg", (325, 400, 835, 725), "같은 길이 표시와 중점 M"),
    ("plane_06", "중1/06평면도형의성질_6.jpg", (835, 170, 1320, 730), "오목한 사각형의 각 위치"),
    ("solid_08", "중1/07입체도형의성질_8.jpg", (790, 135, 1222, 625), "맞붙은 두 원뿔과 4·5·6cm"),
    ("solid_10", "중1/07입체도형의성질_10.jpg", (650, 115, 1245, 455), "오각형의 길이·높이·수직 표시"),
    ("solid_12", "중1/07입체도형의성질_12.jpg", (785, 145, 1245, 740), "정육면체의 대각선·숨은선"),
    ("solid_14", "중1/07입체도형의성질_14.jpg", (855, 145, 1322, 685), "사분원 고리와 회전축·3cm 구간"),
]

BODIES = {
    "extra_line_midpoints": r"""
\coordinate (A) at (0,0);
\coordinate (M) at (2.4,0);
\coordinate (P) at (4.2,0);
\coordinate (C) at (4.8,0);
\coordinate (N) at (6,0);
\coordinate (B) at (7.2,0);
\draw (A)--(B);
\foreach \p in {A,M,P,C,N,B} {
  \fill (\p) circle (1pt);
  \node[below] at (\p) {$\p$};
}
\draw[dashed,thin] (A) to[bend left=12] node[above] {$a$} (C);
\draw[dashed,thin] (C) to[bend left=18] node[above] {$b$} (B);
""",
    "extra_circle_chords": r"""
\draw (0,0) circle (1.5);
\draw (150:1.5)--(80:1.5);
\draw (220:1.5)--(40:1.5);
\draw (280:1.5)--(330:1.5);
\begin{scope}[xshift=4.2cm]
\draw (0,0) circle (1.5);
\draw (145:1.5)--(320:1.5);
\draw (215:1.5)--(45:1.5);
\draw (90:1.5)--(270:1.5);
\end{scope}
""",
    "extra_points_line": r"""
\draw (0,0)--(5,0) node[right] {$l$};
\coordinate (P) at (1.3,1.5);
\coordinate (Q) at (3.6,1);
\fill (P) circle (1pt) (Q) circle (1pt);
\node[above] at (P) {$P$};
\node[above right] at (Q) {$Q$};
""",
    "extra_equilateral_connection": r"""
\coordinate (A) at (2,3.464102);
\coordinate (B) at (0,0);
\coordinate (C) at (4,0);
\coordinate (D) at (4,2.309401);
\coordinate (E) at (2,1.154701);
\draw (A)--(B)--(C)--cycle;
\draw (A)--(D)--(C)--(E);
\draw (B)--(D);
\node[above] at (A) {$A$};
\node[below left] at (B) {$B$};
\node[below right] at (C) {$C$};
\node[right] at (D) {$D$};
\node[above left] at (E) {$E$};
""",
    "extra_equal_segments": r"""
\coordinate (A) at (-2,0);
\coordinate (B) at (2,0);
\coordinate (M) at (0,0);
\coordinate (P) at (-0.72,2.4);
\coordinate (Q) at (-0.389725,1.299083);
\tikzset{single/.style={postaction={decorate},decoration={markings,
  mark=at position 0.5 with {\draw (0,-3pt)--(0,3pt);}}}}
\tikzset{double/.style={postaction={decorate},decoration={markings,
  mark=at position 0.5 with {\draw (-1.4pt,-3pt)--(-1.4pt,3pt);
    \draw (1.4pt,-3pt)--(1.4pt,3pt);}}}}
\draw[single] (A)--(P);
\draw[single] (Q)--(B);
\draw[double] (A)--(M);
\draw[double] (M)--(B);
\draw (P)--(M);
\node[below left] at (A) {$A$};
\node[below right] at (B) {$B$};
\node[below] at (M) {$M$};
\node[above] at (P) {$P$};
\node[right] at (Q) {$Q$};
""",
    "plane_06": r"""
\coordinate (A) at (0,3);
\coordinate (B) at (4,0);
\coordinate (C) at (0.482787,-2.295476);
\coordinate (D) at (1.221479,0.140446);
\draw (A)--(B)--(C)--(D)--cycle;
\pic[draw,angle radius=6mm,angle eccentricity=1.5,"$30^\circ$"] {angle=D--A--B};
\pic[draw,angle radius=6mm,angle eccentricity=1.5,"$70^\circ$"] {angle=A--B--C};
\pic[draw,angle radius=6mm,angle eccentricity=1.5,"$40^\circ$"] {angle=B--C--D};
\pic[draw,angle radius=4mm,angle eccentricity=1.6,"$x$"] {angle=A--D--C};
\node[above left] at (A) {$A$};
\node[right] at (B) {$B$};
\node[below left] at (C) {$C$};
\node[right] at (D) {$D$};
""",
    "solid_08": r"""
\coordinate (T) at (0,1.5);
\coordinate (L) at (-2,0);
\coordinate (R) at (2,0);
\coordinate (B) at (0,-2.236068);
\fill[gray!12] (T)--(L)--(B)--(R)--cycle;
\draw (L)--(T)--(R)--(B)--cycle;
\draw[dashed] (L) arc[start angle=180,end angle=0,x radius=2,y radius=0.5];
\draw (L) arc[start angle=180,end angle=360,x radius=2,y radius=0.5];
\fill (0,0) circle (1pt);
\draw (0,0)--(R);
\draw[dashed,thin] (0.05,1.62) to[bend left=15] (2.1,0.08);
\draw[dashed,thin] (2.12,-0.05) to[bend left=15] (0.05,-2.36);
\node[right] at (1.35,1.2) {$5\,\mathrm{cm}$};
\node[right] at (1.5,-1.45) {$6\,\mathrm{cm}$};
\node[below] at (0.95,-0.38) {$4\,\mathrm{cm}$};
""",
    "solid_10": r"""
\draw[fill=gray!12] (0,0)--(5,0)--(5,2)--(2.5,4)--(0,2)--cycle;
\draw[dashed] (2.5,4)--(2.5,0);
\draw (0,0.18)--(0.18,0.18)--(0.18,0);
\draw (2.5,0.18)--(2.68,0.18)--(2.68,0);
\node[left] at (-0.05,1) {$4\,\mathrm{cm}$};
\node[right] at (5.05,1) {$4\,\mathrm{cm}$};
\node[right] at (2.55,2) {$8\,\mathrm{cm}$};
\draw[dashed,thin] (0,-0.1) to[bend right=12] node[below] {$10\,\mathrm{cm}$} (5,-0.1);
""",
    "solid_12": r"""
\coordinate (A) at (1.2,4.2);
\coordinate (B) at (0,3);
\coordinate (C) at (3.6,3);
\coordinate (D) at (4.8,4.2);
\coordinate (E) at (1.2,1.2);
\coordinate (F) at (0,0);
\coordinate (G) at (3.6,0);
\coordinate (H) at (4.8,1.2);
\fill[gray!12] (C)--(A)--(F)--cycle;
\fill[gray!18] (C)--(H)--(F)--cycle;
\draw (A)--(B)--(C)--(D)--cycle;
\draw (B)--(F)--(G)--(C) (D)--(H)--(G);
\draw[dashed] (A)--(E)--(F) (E)--(H);
\draw (A)--(C)--(F)--(A)--(H)--(C) (F)--(H);
\node[above left] at (A) {$A$};
\node[left] at (B) {$B$};
\node[right] at (C) {$C$};
\node[above right] at (D) {$D$};
\node[left] at (E) {$E$};
\node[below left] at (F) {$F$};
\node[below right] at (G) {$G$};
\node[right] at (H) {$H$};
\draw[dashed,thin] (0,-0.12) to[bend right=12] node[below] {$6\,\mathrm{cm}$} (3.6,-0.12);
""",
    "solid_14": r"""
\fill[gray!15] (0,3) arc[start angle=90,end angle=180,radius=3]
  --(-1.5,0) arc[start angle=180,end angle=90,radius=1.5]--cycle;
\draw (0,3) arc[start angle=90,end angle=180,radius=3];
\draw (-3,0)--(-1.5,0) arc[start angle=180,end angle=90,radius=1.5];
\draw (0,1.5)--(0,3);
\draw[dashed] (0,-0.35)--(0,3.9) node[above] {$l$};
\draw[dashed,thin] (-1.5,0)--(0,0);
\draw[->,thin] (0.2,3.6) arc[start angle=0,end angle=310,x radius=0.2,y radius=0.07];
\node[below] at (-2.25,-0.03) {$3\,\mathrm{cm}$};
\node[below] at (-0.75,-0.03) {$3\,\mathrm{cm}$};
\node[right] at (0.12,0.75) {$3\,\mathrm{cm}$};
\node[right] at (0.12,2.25) {$3\,\mathrm{cm}$};
""",
}


def reference_code(sample_id):
    return HEADER + BODIES[sample_id].strip() + FOOTER
