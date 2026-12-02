"use strict";

const translations = {
  en: {
    skip: "Skip to application",
    brandCaption: "Financial reasoning benchmark",
    institution: "Fudan University",
    title: "Better financial reasoning starts with better evidence.",
    intro: "Explore the evidence behind a financial answer. Request the FinER benchmark materials for chart interpretation, report-table reasoning, and answerability assessment.",
    applyNow: "Fill in the application",
    chartAlt: "The core benchmark contains 110 questions: 30 chart interpretation, 30 table reasoning, and 50 answerability assessment questions.",
    chartCaption: "110 authored questions. Three complementary financial reasoning tasks.",
    chartDescription: "Align the year, series, axis, and unit across charts based on published financial figures.",
    tableDescription: "Select complete report-table evidence, aggregate rows, and calculate financial quantities.",
    answerDescription: "Check what the evidence supports with 25 matched pairs and four response statuses.",
    processTitle: "How access works",
    stepOneTitle: "Send your request",
    stepOneDescription: "Tell us which materials you need and how you plan to use them.",
    stepTwoTitle: "We review it",
    stepTwoDescription: "The project team reviews your request manually.",
    stepThreeTitle: "Hear back by email",
    stepThreeDescription: "We will contact you about access or any further details needed.",
    applicationTitle: "Request data access",
    applicationIntro: "A short introduction helps us understand your request. All marked fields are required.",
    nameLabel: "Full name",
    emailLabel: "Email address",
    emailHint: "We will reply to this address.",
    affiliationLabel: "University / organization",
    affiliationHint: "Independent researchers are welcome; enter “Independent” if applicable.",
    datasetsLabel: "Which benchmarks would you like?",
    datasetsHint: "Select at least one. You can request all three.",
    chartOption: "Chart interpretation · 30 questions",
    tableOption: "Report-table reasoning · 30 questions",
    answerOption: "Answerability assessment · 50 questions",
    datasetError: "Select at least one benchmark.",
    requiredError: "Please complete this field.",
    purposeLabel: "Intended use",
    purposeHint: "Briefly describe your project, evaluation, or research question.",
    urlLabel: "Project or profile URL",
    urlHint: "A lab page, project repository, or personal website.",
    optional: "optional",
    consent: "I agree that the FinER project team may use these details to review my request and contact me about data access.",
    licenseConsent: "I have read and accept the ",
    licenseName: "MIT License",
    licenseTerms: " and the applicable third-party source terms.",
    licenseTitle: "License and source terms",
    licenseScope: "The MIT License applies to FinER's original project code and project-authored benchmark content. Third-party financial reports, public datasets, and the Fudan University emblem retain their original rights and terms. MIT does not relicense these third-party materials.",
    licenseCopy: "The full MIT License text is provided below. Preserve the copyright and license notice when distributing covered materials.",
    licenseDownload: "Download the license text",
    submit: "Submit request",
    submitNote: "You may be asked to complete a verification step. Submitting a request does not automatically grant access.",
    privacyTitle: "How your application is handled",
    privacyCopy: "This form is processed by FormSubmit and forwarded to the FinER project mailbox. The project team uses your submitted information to review your request and reply by email.",
    privacyLink: "FormSubmit privacy policy",
    footerProject: "A financial reasoning benchmark proposed by our team at Fudan University.",
    thankYouTitle: "Thank you for your request.",
    thankYouCopy: "Your application has been sent for manual review. The FinER project team will contact you at the email address you provided about access or any further details needed.",
    thankYouNote: "This confirmation does not grant data access. If you need to update your request, submit the form again and mention your earlier application.",
    returnLink: "Back to FinER",
  },
  zh: {
    skip: "跳转到申请表",
    brandCaption: "金融推理评测数据集",
    institution: "复旦大学",
    title: "可靠的金融推理，从准确的证据开始。",
    intro: "关注金融答案背后的证据。申请 FinER 评测材料，研究图表理解、财报表格推理与可回答性判断。",
    applyNow: "填写申请",
    chartAlt: "本评测集共 110 道题：30 道图表理解、30 道表格推理和 50 道可回答性判断。",
    chartCaption: "110 道人工编写题目，覆盖三类互补的金融推理任务。",
    chartDescription: "依据公开财务数据制作图表，考察年份、系列、坐标轴和单位的对齐。",
    tableDescription: "选取完整的财报表格证据，汇总相关行并计算金融指标。",
    answerDescription: "通过 25 组成对问题与四类回答状态，判断证据能够支持什么结论。",
    processTitle: "申请流程",
    stepOneTitle: "提交申请",
    stepOneDescription: "选择需要的数据集，并简要说明使用目的。",
    stepTwoTitle: "人工审核",
    stepTwoDescription: "项目团队将人工查看你的申请。",
    stepThreeTitle: "邮件联系",
    stepThreeDescription: "我们会通过邮件联系你，说明访问方式或需要补充的信息。",
    applicationTitle: "申请数据访问",
    applicationIntro: "请简要介绍你的需求，带星号的项目为必填项。",
    nameLabel: "姓名",
    emailLabel: "电子邮箱",
    emailHint: "我们将通过此邮箱回复。",
    affiliationLabel: "学校 / 机构",
    affiliationHint: "也欢迎独立研究者，可填写“独立研究者”。",
    datasetsLabel: "你希望申请哪些数据集？",
    datasetsHint: "请至少选择一项，也可以申请全部三项。",
    chartOption: "图表理解 · 30 道题",
    tableOption: "财报表格推理 · 30 道题",
    answerOption: "可回答性判断 · 50 道题",
    datasetError: "请至少选择一个数据集。",
    requiredError: "请填写此项。",
    purposeLabel: "使用目的",
    purposeHint: "简要说明你的项目、评测计划或研究问题。",
    urlLabel: "项目或个人主页",
    urlHint: "例如实验室主页、项目仓库或个人网站。",
    optional: "选填",
    consent: "我同意 FinER 项目团队使用以上信息审核申请，并就数据访问事宜与我联系。",
    licenseConsent: "我已阅读并接受 ",
    licenseName: "MIT 开源协议",
    licenseTerms: "，并遵守适用的第三方来源条款。",
    licenseTitle: "开源协议与来源条款",
    licenseScope: "MIT 协议适用于 FinER 的原创项目代码和自行编写的评测内容。第三方财务报告、公开数据集和复旦大学校徽保留其原有权利与条款，MIT 协议不对这些第三方材料重新授权。",
    licenseCopy: "以下为完整的 MIT 协议英文原文。分发本协议覆盖的材料时，需保留版权和许可声明。",
    licenseDownload: "下载协议原文",
    submit: "提交申请",
    submitNote: "提交时可能需要完成验证。提交申请不代表已获得数据访问权限。",
    privacyTitle: "申请信息如何处理",
    privacyCopy: "此表单由 FormSubmit 处理，并转发至 FinER 项目邮箱。项目团队使用你提交的信息审核申请，并通过邮件回复。",
    privacyLink: "FormSubmit 隐私政策",
    footerProject: "我们在复旦大学提出的金融推理评测基准。",
    thankYouTitle: "感谢你的申请。",
    thankYouCopy: "申请已发送，等待人工审核。FinER 项目团队将通过你填写的邮箱联系你，说明访问方式或需要补充的信息。",
    thankYouNote: "本页面不代表已获得数据访问权限。如需修改申请，请重新填写表单，并注明之前的申请信息。",
    returnLink: "返回 FinER",
  },
};

let currentLanguage = new URLSearchParams(window.location.search).get("lang") === "zh" ? "zh" : "en";

function setLanguage(language) {
  currentLanguage = language === "zh" ? "zh" : "en";
  document.documentElement.lang = currentLanguage === "zh" ? "zh-CN" : "en";
  if (document.getElementById("license-title")) {
    document.title = currentLanguage === "zh" ? "FinER · 开源协议" : "FinER · License and source terms";
  } else if (document.getElementById("thanks-title")) {
    document.title = currentLanguage === "zh" ? "FinER · 申请已收件" : "FinER · Application received";
  } else {
    document.title = currentLanguage === "zh" ? "FinER · 数据申请" : "FinER · Data access";
  }
  const copy = translations[currentLanguage];
  document.querySelectorAll("[data-i18n]").forEach((element) => {
    const value = copy[element.getAttribute("data-i18n")];
    if (value) element.textContent = value;
  });
  document.querySelectorAll("[data-i18n-alt]").forEach((element) => {
    element.alt = copy[element.getAttribute("data-i18n-alt")];
  });
  const toggle = document.getElementById("language-toggle");
  if (toggle) {
    toggle.textContent = currentLanguage === "zh" ? "English" : "中文";
    toggle.lang = currentLanguage === "zh" ? "en" : "zh-CN";
    toggle.setAttribute("aria-label", currentLanguage === "zh" ? "Switch to English" : "切换到中文");
  }
  const languageInput = document.getElementById("submission-language");
  if (languageInput) languageInput.value = currentLanguage === "zh" ? "中文" : "English";
  const nextPage = document.getElementById("next-page");
  if (nextPage && /^https?:$/.test(window.location.protocol)) {
    const next = new URL("thank-you.html", window.location.href);
    next.search = currentLanguage === "zh" ? "?lang=zh" : "";
    next.hash = "";
    nextPage.value = next.href;
  }
  const returnLink = document.getElementById("return-link");
  if (returnLink) returnLink.href = currentLanguage === "zh" ? "./?lang=zh" : "./";
  const licenseLink = document.getElementById("license-link");
  if (licenseLink) licenseLink.href = currentLanguage === "zh" ? "license.html?lang=zh" : "license.html";
  const error = document.getElementById("dataset-error");
  if (error && !error.hidden) error.textContent = copy.datasetError;
}

document.getElementById("language-toggle")?.addEventListener("click", () => {
  setLanguage(currentLanguage === "en" ? "zh" : "en");
});

const form = document.getElementById("request-form");
if (form) {
  const datasetInputs = Array.from(form.querySelectorAll('input[name="datasets[]"]'));
  const error = document.getElementById("dataset-error");
  // Browser validation also runs on keyboard submission. Requiring the first
  // checkbox only while none are selected means any of the three can satisfy it.
  const updateDatasetValidity = () => {
    const selected = datasetInputs.some((input) => input.checked);
    datasetInputs[0].required = !selected;
    if (selected) {
      error.hidden = true;
      datasetInputs.forEach((input) => input.removeAttribute("aria-invalid"));
    }
    return selected;
  };
  datasetInputs.forEach((input) => input.addEventListener("change", updateDatasetValidity));
  datasetInputs[0].addEventListener("invalid", () => {
    error.textContent = translations[currentLanguage].datasetError;
    error.hidden = false;
    datasetInputs.forEach((input) => input.setAttribute("aria-invalid", "true"));
  });
  form.querySelectorAll("input[required]:not([type=checkbox]), textarea[required]").forEach((input) => {
    input.addEventListener("input", () => input.setCustomValidity(""));
  });
  form.addEventListener("submit", (event) => {
    const selected = updateDatasetValidity();
    for (const input of form.querySelectorAll("input[required]:not([type=checkbox]), textarea[required]")) {
      input.value = input.value.trim();
      input.setCustomValidity(input.value ? "" : translations[currentLanguage].requiredError);
    }
    if (!selected || !form.checkValidity()) {
      event.preventDefault();
      form.reportValidity();
    }
    // A valid form uses a normal POST to FormSubmit. Do not show a successful
    // submission locally: only the provider redirects to the confirmation page.
  });
  updateDatasetValidity();
}

setLanguage(currentLanguage);
