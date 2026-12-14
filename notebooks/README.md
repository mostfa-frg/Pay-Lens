# EasyPay AI | Doctor demonstration

Use VS Code with Python and Jupyter extensions. Extract the entire branch ZIP first. Open the folder containing `app`, `demo` and `notebooks`. From that folder run the following in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Choose the .venv kernel in any notebook and select **Run All**. Labs 01–08 include saved outputs and each starts independently. They require the surrounding project files. For a short presentation, show 02, 05 and 07 first.

| Lab | What to show | What to say |
|---|---|---|
| [01 Image](01_Image.ipynb) | Arabic receipt and rejected input | بنفحص محتوى الصورة وحجمها قبل ما تتبعت، وبنشيل الـ metadata. |
| [02 Gemini](02_Gemini.ipynb) | Subtotal 13,000 vs net 13,685 | ده رد تجريبي. بنمرره على نفس كود التحقق اللي بنستخدمه مع Gemini. |
| [03 Review](03_Review.ipynb) | Custom category 42 and a rejected label | الموديل بيقترح اسم، لكن الـ ID لازم ييجي من قائمة المستخدم. |
| [04 FAQ](04_FAQ.ipynb) | Citation and unknown question | الإجابة من سؤال معتمد، ولو مفيش تطابق بنطلب توضيح. |
| [05 Spending](05_Spending.ipynb) | Monthly comparison and swapped user | الباك إند هو اللي بيحسب. هنا بنجرب بأرقام افتراضية وبنرفض تقرير مستخدم تاني. |
| [06 SMS](06_SMS.ipynb) | Arabic digits, foreign currency and OTP | بنحلل الرسالة محليًا ونرجع مسودة للمراجعة، من غير قراءة رسائل الموبايل. |
| [07 API](07_API.ipynb) | 401, retry and 503 | لو الرد غير صالح بنحاول مرة تانية، ولو فشلنا مش بنخترع أرقام. |
| [08 Evaluation](08_Evaluation.ipynb) | Deliberate scoring error and optional live OCR | بنقيس كل حقل لوحده. نجاح اختبار الكود لوحده مش دليل على دقة الموديل. |

For live OCR use Lab 08, verify your account has access to the configured model and set LIVE to True. The hidden prompt accepts a key for this kernel only. Only enable this with approval to share the photos. This sends real receipt images and category names to Google and may incur charges. Reset LIVE to False, restart the kernel and clear any private outputs before sharing. The [full API walkthrough](EasyPay_Gemini_Receipt_Test.ipynb) runs the same three photos through the multipart endpoint.

## Uploaded receipt photos

Use these files in [local Swagger](../README.md#local-swagger-ui) or run the notebooks offline. These are the original photos. Review visible personal details before any further sharing. The labels in `demo/cases.py` are human transcriptions. The offline replies are simulated and measure validation behavior only.

| Photo | Final amount | Notes |
|---|---:|---|
| [Supermarket](samples/supermarket.png) | 146500 | 16 March 2022 |
| [Dining](samples/dining.png) | 13685 | 13000 + 650 + 35 |
| [Restaurant](samples/restaurant.png) | 9150 | 8200 + 820 + 45 + 85 |

The currency is unclear in all three photos. The two restaurant dates are ambiguous. The reference values use null in these cases.

## [09 · Real CORU test receipts](09_CORU.ipynb)

Run All once with internet before your presentation. The first run reads 26.3 MB from the [CORU QA test archive](https://huggingface.co/datasets/abdoelsayed/CORU/tree/main/QA), verifies a pinned checksum and saves only masked images and digit regions in the ignored .data/coru-v1 directory. Subsequent local runs use the cache. Delete this folder to clear it. Keep preview outputs out of commits. GitHub Actions skips external samples.

The four manually verified totals are Abu Auf 160.00, LuLu 182.15, LC Waikiki 149.00 and مصاري 137.60 EGP. Optional local digit recognition uses Tesseract on PATH with English trained data. Lab 09 includes the measured output. The Gemini section works independently and requires explicit opt-in. The local test has known coordinates. Gemini sees the whole masked receipt without target coordinates or labels.

**Doctor demo** · ورّي الدكتور إن العميل دفع ٢١٠ جنيه لكن إجمالي الفاتورة ١٦٠. بعدها وضّح إن تحديد مكان الرقم يدويًا بيختبر قراءة الأرقام فقط، وإن اختبار Gemini منفصل.

Source credit goes to Abdallah et al., [ReceiptSense](https://arxiv.org/abs/2406.04493), abdoelsayed/CORU, revision b032b74f26346da8c4c090d37079b51adbadcb6d. Source IDs and masks are recorded in demo/coru.py. The dataset card metadata lists CC BY 4.0 and its text mentions MIT. Check with the publisher before redistributing photos.
