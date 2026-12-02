# Build with LuaLaTeX (the Gemini theme needs fontspec). Run: latexmk
$pdf_mode = 4;
$lualatex = 'lualatex -interaction=nonstopmode -file-line-error %O %S';
$bibtex_use = 2;
$clean_ext = "nav snm";
@default_files = ('poster.tex');
