"""Manually authored drawing targets, never copied from model predictions.

Drawing coordinates are layout units, not additional physical measurements.
These are assistant-reviewed targets, not human-approved ground truth.
"""

HEADER = r"""\documentclass[tikz,border=8pt]{standalone}
\usepackage{amsmath}
\usetikzlibrary{angles,quotes,calc,intersections,decorations.markings}
\begin{document}
\begin{tikzpicture}[line width=0.75pt,line cap=round,line join=round]
"""
FOOTER = "\n\\end{tikzpicture}\n\\end{document}\n"

BODIES = {
    "basic_01": r"""
\coordinate (S) at (0,4);
\coordinate (A) at (-0.8,1.3);
\coordinate (B) at (-2,0);
\coordinate (C) at (1,0);
\coordinate (D) at (2.2,1.3);
\fill[gray!12] (S)--(B)--(C)--(D)--cycle;
\draw (S)--(B)--(C)--(D)--(S)--(C);
\draw[dashed] (S)--(A)--(B) (A)--(D);
""",
    "basic_06": r"""
\coordinate (A) at (1.3,4.2);
\coordinate (B) at (0,3);
\coordinate (C) at (4,3);
\coordinate (D) at (5.3,4.2);
\coordinate (E) at (1.3,1.2);
\coordinate (F) at (0,0);
\coordinate (G) at (4,0);
\coordinate (H) at (5.3,1.2);
\fill[gray!10] (B)--(A)--(D)--(H)--(G)--(F)--cycle;
\draw (B)--(C)--(G)--(F)--cycle (B)--(A)--(D)--(C);
\draw (D)--(H)--(G) (A)--(C);
\draw[dashed] (A)--(E)--(F) (E)--(H);
\node[above] at (A) {$A$};
\node[left] at (B) {$B$};
\node[below right] at (C) {$C$};
\node[above] at (D) {$D$};
\node[left] at (E) {$E$};
\node[left] at (F) {$F$};
\node[below] at (G) {$G$};
\node[right] at (H) {$H$};
""",
    "basic_13": r"""
\coordinate (O) at (0,0);
\coordinate (A) at (1.372,1.372);
\coordinate (B) at (1.94,0);
\coordinate (X) at (2.05,2.05);
\coordinate (Y) at (2.85,0);
\coordinate (P) at (5,0);
\coordinate (C) at (6.372,1.372);
\coordinate (D) at (6.94,0);
\coordinate (Q) at (7.85,0);
\draw (O)--(2.45,2.45) (O)--(3.2,0);
\draw[dashed,thin] (1.94,0) arc[start angle=0,end angle=57,radius=1.94];
\draw[dashed,thin] ($(B)+(100:1.485)$) arc[start angle=100,end angle=134,radius=1.485];
\draw (P)--(7.45,2.45) (P)--(8.2,0);
\draw[dashed,thin] ($(P)+(1.94,0)$) arc[start angle=0,end angle=57,radius=1.94];
\draw[dashed,thin] ($(D)+(100:1.485)$) arc[start angle=100,end angle=134,radius=1.485];
\foreach \p in {O,B,Y,P,D,Q,X} \fill (\p) circle (0.8pt);
\node[below left] at (O) {$O$};
\node[above left] at (A) {$A$};
\node[below] at (B) {$B$};
\node[above left] at (X) {$X$};
\node[below] at (Y) {$Y$};
\node[below left] at (P) {$P$};
\node[above left] at (C) {$C$};
\node[below] at (D) {$D$};
\node[below] at (Q) {$Q$};
""",
    "basic_20": r"""
\coordinate (A) at (3,5.19615);
\coordinate (B) at (0,0);
\coordinate (C) at (6,0);
\coordinate (D) at (2.4,0);
\coordinate (E) at (4.8,2.07846);
\path[name path=AD] (A)--(D);
\path[name path=BE] (B)--(E);
\path[name intersections={of=AD and BE,by=P}];
\draw (A)--(B)--(C)--cycle (B)--(E);
\draw[dashed] (A)--(D);
\node[above] at (A) {$A$};
\node[left] at (B) {$B$};
\node[right] at (C) {$C$};
\node[below] at (D) {$D$};
\node[right] at (E) {$E$};
\node[left] at (P) {$P$};
""",
    "plane_01": r"""
\draw (0,0)--(1.5,2.6)--(3,0)--cycle;
\draw (4,0)--(4.4,2.7)--(6.5,2.3)--(6.7,0)--cycle;
\draw (9,2.9)--(10.3,2.15)--(10.3,0.65)--(9,-0.1)--(7.7,0.65)--(7.7,2.15)--cycle;
\draw (1.5,-2.6) circle (1.3);
\draw (6.7,-3.7)--(4.1,-3.7)--(6,-1.6);
\foreach \x/\y/\n in {-0.5/2.5/1,3.55/2.5/2,7.2/2.6/3,-0.5/-1.7/4,3.55/-1.7/5}
  \node[circle,draw,inner sep=1pt,font=\scriptsize] at (\x,\y) {\n};
""",
    "plane_05": r"""
\coordinate (A) at (0,0);
\coordinate (B) at (3.8637,-1.0353);
\coordinate (C) at (5.3677,3.0990);
\draw (A)--(B)--(C)--cycle;
\pic[draw,angle radius=7mm,angle eccentricity=1.4,"$45^\circ$"] {angle=B--A--C};
\pic[draw,angle radius=6mm,angle eccentricity=1.5,"$95^\circ$"] {angle=C--B--A};
\pic[draw,angle radius=7mm,angle eccentricity=1.4,"$x$"] {angle=A--C--B};
""",
    "plane_07": r"""
\coordinate (B) at (0,0);
\coordinate (A) at ({3*cos(26)},{3*sin(26)});
\coordinate (C) at ({6*cos(26)},0);
\coordinate (D) at ({3*(1+2*cos(52))*cos(26)},{3*(1+2*cos(52))*sin(26)});
\coordinate (E) at ({6*cos(26)+1.8},0);
\draw (B)--($(B)!1.09!(D)$) (B)--($(B)!1.06!(E)$);
\draw (A)--(C)--(D);
\tikzset{equalmark/.style={postaction={decorate},decoration={markings,mark=at position 0.5 with {\draw (0,-0.08)--(0,0.08);\draw (0.07,-0.08)--(0.07,0.08);}}}}
\path[equalmark] (A)--(B);
\path[equalmark] (A)--(C);
\path[equalmark] (C)--(D);
\pic[draw,angle radius=10mm,angle eccentricity=1.35,"$26^\circ$"] {angle=C--B--A};
\pic[draw,angle radius=5mm,angle eccentricity=1.5,"$x$"] {angle=E--C--D};
\node[above left] at (A) {$A$};
\node[left] at (B) {$B$};
\node[below] at (C) {$C$};
\node[above] at (D) {$D$};
\node[below] at (E) {$E$};
""",
    "plane_09": r"""
\coordinate (B) at (0,0);
\coordinate (C) at (4,0);
\coordinate (D) at (5.4,2.42487);
\coordinate (E) at (3.27868,4.54619);
\coordinate (A) at (0,2.25044);
\coordinate (H) at (0,-0.9);
\coordinate (I) at (5,0);
\coordinate (J) at ($(D)+(60:0.9)$);
\coordinate (K) at ($(E)+(135:0.9)$);
\draw (A)--(B)--(C)--(D)--(E)--cycle;
\draw (B)--(H) (C)--(I) (D)--(J) (E)--(K);
\pic[draw,angle radius=5mm,angle eccentricity=1.6,"$125^\circ$"] {angle=B--A--E};
\pic[draw,angle radius=5mm,angle eccentricity=1.5,"$60^\circ$"] {angle=I--C--D};
\pic[draw,angle radius=5mm,angle eccentricity=1.5,"$75^\circ$"] {angle=J--D--E};
\pic[draw,angle radius=5mm,angle eccentricity=1.5,"$80^\circ$"] {angle=K--E--A};
\pic[draw,angle radius=5mm,angle eccentricity=1.5,"$x$"] {angle=H--B--C};
""",
    "solid_05": r"""
\begin{scope}[shift={(9.5,3.4)}]
\draw (0,0) ellipse (0.6 and 0.18);
\draw (-0.6,0)--(-1.65,-2.8) (0.6,0)--(1.65,-2.8);
\draw[dashed] (-1.65,-2.8) arc[start angle=180,end angle=0,x radius=1.65,y radius=0.42];
\draw (-1.65,-2.8) arc[start angle=180,end angle=360,x radius=1.65,y radius=0.42];
\draw[dashed] (-0.6,0)--(-0.6,-2.8) (0.6,0)--(0.6,-2.8);
\draw[dashed] (0,-2.8) ellipse (0.6 and 0.18);
\end{scope}
\draw[fill=gray!15] (0,0) rectangle (0.65,1.8);
\draw[fill=gray!15] (3,0)--(3.8,0)--(3.8,1.8)--cycle;
\draw[fill=gray!15] (0,-3) rectangle (0.9,-1.2);
\draw[fill=gray!15] (3,-3)--(4,-3)--(4,-1.2)--cycle;
\draw[fill=gray!15] (6,-3)--(6.8,-3)--(6.8,-1.2)--(6.4,-1.2)--(6.4,-2.05)--(6,-2.05)--cycle;
\foreach \x/\y/\n in {1/0/1,4.1/0/2,0.9/-3/3,4/-3/4,7.1/-3/5}{
  \draw[dashed,thin] (\x,\y-0.25)--(\x,\y+2.35);
  \draw[->] (\x+0.22,\y+2.15) arc[start angle=0,end angle=320,x radius=0.22,y radius=0.08];
}
\foreach \x/\y/\n in {-0.5/2/1,2.5/2/2,-0.5/-1/3,2.5/-1/4,5.5/-1/5}
  \node[circle,draw,inner sep=1pt,font=\scriptsize] at (\x,\y) {\n};
\draw[thin] (0.12,1.8)--(0.12,1.68)--(0,1.68);
\draw[thin] (3.8,0.12)--(3.68,0.12)--(3.68,0);
\draw[thin] (0.12,-1.2)--(0.12,-1.32)--(0,-1.32);
\draw[thin] (0.78,-1.2)--(0.78,-1.32)--(0.9,-1.32);
\draw[thin] (4,-2.88)--(3.88,-2.88)--(3.88,-3);
""",
    "solid_07": r"""
\fill[gray!12] (-1.5,0)--(-1.5,-4)
  arc[start angle=180,end angle=360,x radius=1.5,y radius=0.45]
  --(1.5,0) arc[start angle=0,end angle=180,x radius=1.5,y radius=0.45]--cycle;
\draw (-1.5,0)--(-1.5,-4) (1.5,0)--(1.5,-4);
\draw (0,0) ellipse (1.5 and 0.45);
\draw[dashed] (-1.5,-4) arc[start angle=180,end angle=0,x radius=1.5,y radius=0.45];
\draw (-1.5,-4) arc[start angle=180,end angle=360,x radius=1.5,y radius=0.45];
\fill (0,0) circle (1pt);
\draw (0,0)--(1.5,0);
\node[above] at (0.95,0.6) {$3\,\mathrm{cm}$};
""",
    "solid_09": r"""
\coordinate (A) at (0,6);
\coordinate (B) at (8,6);
\coordinate (C) at (11,9);
\coordinate (D) at (3,9);
\coordinate (E) at (0,0);
\coordinate (F) at (8,0);
\coordinate (G) at (11,3);
\coordinate (H) at (3,3);
\draw (A)--(B)--(F)--(E)--cycle (A)--(D)--(C)--(B) (C)--(G)--(F);
\draw[dashed] (D)--(H)--(E) (H)--(G);
\draw (5.5,7.5) ellipse (2.6 and 0.85);
\draw[dashed] (5.5,1.5) ellipse (2.6 and 0.85);
\draw[dashed] (2.9,7.5)--(2.9,1.5) (8.1,7.5)--(8.1,1.5);
\fill (5.5,7.5) circle (1.2pt);
\draw (5.5,7.5)--(8.1,7.5);
\node[above] at (7.2,7.65) {$3\,\mathrm{cm}$};
\node[below] at (4,-0.15) {$8\,\mathrm{cm}$};
\node[below right] at (9.5,1.5) {$8\,\mathrm{cm}$};
\node[right] at (11.15,6) {$6\,\mathrm{cm}$};
""",
    "solid_11": r"""
\coordinate (S) at (0,4);
\coordinate (O) at (0,0);
\coordinate (L) at (-3,0);
\coordinate (R) at (3,0);
\fill[gray!12] (L)--(S)--(R) arc[start angle=0,end angle=-180,x radius=3,y radius=0.65]--cycle;
\draw (L)--(S)--(R);
\draw[dashed] (L) arc[start angle=180,end angle=0,x radius=3,y radius=0.65];
\draw (L) arc[start angle=180,end angle=360,x radius=3,y radius=0.65];
\draw (S)--(O)--(R);
\draw (0,0.22)--(0.22,0.22)--(0.22,0);
\node[left] at (0,2) {$12\,\mathrm{cm}$};
\node[below] at (1.5,-0.05) {$9\,\mathrm{cm}$};
\draw[dashed,thin] (0.25,4.1)--(3.25,0.1);
\node[right] at (1.9,2.25) {$15\,\mathrm{cm}$};
""",
    "solid_15": r"""
\fill[gray!12] (-1.5,0)--(-1.5,-3.7)
  arc[start angle=180,end angle=360,x radius=1.5,y radius=0.45]
  --(1.5,0) arc[start angle=0,end angle=180,x radius=1.5,y radius=0.45]--cycle;
\draw (-1.5,0)--(-1.5,-3.7) (1.5,0)--(1.5,-3.7);
\draw (0,0) ellipse (1.5 and 0.45);
\draw[dashed] (-1.5,-3.7) arc[start angle=180,end angle=0,x radius=1.5,y radius=0.45];
\draw (-1.5,-3.7) arc[start angle=180,end angle=360,x radius=1.5,y radius=0.45];
\fill (0,-3.7) circle (1pt);
\draw (0,-3.7)--(1.5,-3.7);
\node[below] at (1,-4.3) {$12\,\mathrm{cm}$};
\draw[fill=gray!12] (5,-2) circle (1.5);
\draw[dashed] (3.5,-2) arc[start angle=180,end angle=0,x radius=1.5,y radius=0.45];
\draw (3.5,-2) arc[start angle=180,end angle=360,x radius=1.5,y radius=0.45];
\fill (5,-2) circle (1pt);
\draw (5,-2)--(6.5,-2);
\draw[thin] (6.1,-2)--(6.6,-1.65);
\node[right] at (6.65,-1.6) {$12\,\mathrm{cm}$};
""",
}

TRAIN_IDS = ["plane_01", "plane_05", "solid_05", "solid_07", "solid_09", "solid_15"]
VALIDATION_IDS = ["plane_07", "plane_09", "solid_11"]
TEST_IDS = ["basic_01", "basic_06", "basic_13", "basic_20"]
SMOKE_IDS = ["solid_07", "plane_05", "solid_09"]


def reference_code(sample_id):
    return HEADER + BODIES[sample_id].strip() + FOOTER


def group_id(sample_id):
    # Keep the cylinder examples together even though their questions differ.
    if sample_id in {"solid_07", "solid_15"}:
        return "cylinder_radius_family"
    return "source_problem_" + sample_id
