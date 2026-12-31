"""Create an original synthetic Persian/Arabic test document. No external content."""
from pathlib import Path
from docx import Document
import argparse
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
a.output.mkdir(parents=True,exist_ok=True)
d=Document()
d.add_heading('راهنمای آزمایشی پردازش متن',1)
d.add_paragraph('این نوشته صرفاً برای آزمایش نرم‌افزار ساخته شده است. پژوهشگر می‌خواهد متن را بدون تغییر منبع جست‌وجو کند.')
d.add_paragraph('این نمونه شامل واژه‌های فارسی و عربی مانند كتاب و کِتاب و اعداد ۱۲۳ است.')
d.add_heading('داده‌های نمونه',2)
t=d.add_table(rows=2,cols=2)
t.cell(0,0).text='عنوان';t.cell(0,1).text='مقدار'
t.cell(1,0).text='نمونه';t.cell(1,1).text='۱۲'
d.save(a.output/'demo.docx')
print(a.output/'demo.docx')
