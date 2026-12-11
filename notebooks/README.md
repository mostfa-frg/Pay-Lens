# EasyPay AI | Doctor demonstration

Use VS Code with Python and Jupyter extensions. Extract the entire branch ZIP first. Open the folder containing `app`, `demo` and `notebooks`. From that folder run the following in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Choose the .venv kernel in any notebook and select **Run All**. The numbered labs include saved outputs and each starts independently. They require the surrounding project files. For a short presentation, show 02, 05 and 07 first.

| Lab | What to show | What to say |
|---|---|---|
| [01 Image](01_Image.ipynb) | Arabic receipt and rejected input | بنفحص محتوى الصورة وحجمها قبل ما تتبعت، وبنشيل الـ metadata. |
| [02 Gemini](02_Gemini.ipynb) | Subtotal 100 vs total 115 | ده رد تجريبي. بنمرره على نفس كود التحقق اللي بنستخدمه مع Gemini. |
| [03 Review](03_Review.ipynb) | Custom category 42 and a rejected label | الموديل بيقترح اسم، لكن الـ ID لازم ييجي من قائمة المستخدم. |
| [04 FAQ](04_FAQ.ipynb) | Citation and unknown question | الإجابة من سؤال معتمد، ولو مفيش تطابق بنطلب توضيح. |
| [05 Spending](05_Spending.ipynb) | Monthly comparison and swapped user | الباك إند هو اللي بيحسب. هنا بنجرب بأرقام افتراضية وبنرفض تقرير مستخدم تاني. |
| [06 SMS](06_SMS.ipynb) | Arabic digits, foreign currency and OTP | بنحلل الرسالة محليًا ونرجع مسودة للمراجعة، من غير قراءة رسائل الموبايل. |
| [07 API](07_API.ipynb) | 401, retry and 503 | لو الرد غير صالح بنحاول مرة تانية، ولو فشلنا مش بنخترع أرقام. |
| [08 Evaluation](08_Evaluation.ipynb) | Deliberate scoring error and optional live OCR | بنقيس كل حقل لوحده. نجاح اختبار الكود لوحده مش دليل على دقة الموديل. |

For live OCR use Lab 08, verify your account has access to the configured model and set LIVE to True. The hidden prompt accepts a key for this kernel only. This sends synthetic images and category names to Google and may incur charges. Reset LIVE to False, restart the kernel and clear any private outputs before sharing. The older unnumbered notebook is historical.
