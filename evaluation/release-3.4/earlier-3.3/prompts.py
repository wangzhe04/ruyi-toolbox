import os as _o,sys as _s; _s.path.insert(0,_o.path.normpath(_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),".."))); from paths import EVAL,SRC,WORKBENCH,MODELS,PYTHON
import sys
R=EVAL+"tb33/"
rd=lambda p: open(R+p,encoding="utf-8").read()
PY=WORKBENCH+"/mcp/ai-computer-control/python_embed/python.exe"
def prompt(run, recipe):
    here=EVAL+"tb33run/"+run
    return f"""你是一个办公助手，在用户的 Windows 电脑上做事。只在当前文件夹 {here} 里读写，不要去看别处的文件夹。不要问问题，用户不在，自己把事情做完。

【用户说的话】
{open(EVAL+"scratch/set1/task.txt",encoding="utf-8").read().replace("{output}", here+chr(92)+"总表.xlsx").replace("这个文件夹里", "文件夹 "+here+chr(92)+"files 里")}
把最后要告诉用户的话写进 {here}\\说明.md，同时作为你的最终回答。

【你有的工具】
Python 用这一个：{PY}（自带 pandas 3.0.5、openpyxl 3.1.5、xlsxwriter；没有别的库，也不能联网）。可以写脚本再运行。脚本放在 {here} 里。
另外三个现成的工具从命令行用（看 tools.py 开头的说明）：file_read、excel_read、write_excel。

{recipe}
"""
if __name__=="__main__":
    shipped = "【这件事的做法】\n"+rd("playbook.txt").replace("{folder}", "files").replace("{output}", "总表.xlsx")+"\n\n【技能：表格分析】\n"+rd("spreadsheet-skill.md")
    for r in ("A1","A2"): open(EVAL+f"tb33run/{r}-prompt.txt","w",encoding="utf-8").write(prompt(r,shipped))
    sys.stdout.reconfigure(encoding="utf-8"); print(prompt("A1",shipped))
