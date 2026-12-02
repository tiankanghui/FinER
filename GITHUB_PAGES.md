# FinER 数据申请页

网站源文件位于 `docs/`，无需安装依赖或构建。申请通过 FormSubmit 转发至已配置的项目收件邮箱，由项目团队人工处理。README 和网站不展示收件邮箱，也不提供收件邮箱的 `mailto:` 链接。

## 本地查看

直接打开 `docs/index.html` 即可查看页面。也可以在仓库根目录运行：

```bash
python3 -m http.server 8080 --directory docs
```

浏览器访问 `http://localhost:8080/`。默认英文，右上角可切换中文；`?lang=zh` 可直接打开中文页面。

## 发布到 GitHub Pages

仓库已配置 `.github/workflows/pages.yml`，自动发布 `docs/` 目录。

1. 将 `docs/` 和 `.github/workflows/pages.yml` 提交并推送到 GitHub 仓库的 `main` 分支。
2. 在仓库 **Settings → Pages → Build and deployment → Source** 中选择 **GitHub Actions**。
3. 在 **Actions → Publish data application page → Run workflow** 中手动触发首次发布。之后修改 `docs/` 并推送到 `main` 会自动发布。
4. 以 Pages 设置页或 Actions 部署输出显示的地址为准。对于 `tiankanghui/FinER`，默认地址预计为 `https://tiankanghui.github.io/FinER/`。

GitHub Pages 对仓库可见性和账户套餐有要求。若设置页提示当前仓库不支持 Pages，需要先解决对应的账户或仓库条件。

### `Get Pages site failed` / `HttpError: Not Found`

这个错误出现在 `Configure GitHub Pages` 步骤，表示工作流无法读取仓库的 Pages 配置，部署尚未进入网站文件上传阶段。

1. 使用具有仓库管理员或维护者权限的账户，打开 [Settings → Pages](https://github.com/tiankanghui/FinER/settings/pages)。
2. 在 **Build and deployment → Source** 中选择 **GitHub Actions**。本仓库已有自定义发布工作流，选择后无需再添加其他模板。
3. 回到失败的 **Publish data application page** 运行，选择 **Re-run all jobs**；也可以在工作流主页选择 **Run workflow → main**。
4. 如果 Pages 设置中提示套餐或仓库可见性不满足要求，先解决该提示。若已有正确配置但仍报 404，请由管理员确认仓库 Pages 功能可访问，且工作流被授予 `pages: write` 权限；本仓库工作流已声明该权限。

`configure-pages` 的 `enablement` 参数默认为 `false`。仅添加 `enablement: true` 不能替代首次设置：该参数要求提供具有相应权限的额外令牌，不能仅使用默认的 `GITHUB_TOKEN`。本项目采用在仓库设置中启用 Pages 的方式，无需额外创建令牌。

## 首次启用收件

1. 在已发布的网站提交一份真实的测试申请。
2. 打开项目收件邮箱，找到 FormSubmit 的激活邮件，点击确认链接；必要时查看垃圾邮件。
3. 激活后再提交一次测试申请，并确认收件箱收到包含姓名、邮箱、机构、数据集和使用目的的邮件。

**首次提交可能只触发激活邮件。完成激活并确认测试申请收到后，表单才算正式可用。** 页面没有数据库或自动审批，团队需通过邮件人工回复。

## 修改网站

- `docs/index.html`：页面结构、表单字段、收件邮箱。
- `docs/styles.css`：布局、配色和移动端适配。
- `docs/app.js`：中英文文字、数据集必选校验和确认页地址。
- `docs/thank-you.html`：FormSubmit 成功处理表单后的返回页面。
- `docs/license.html`、`docs/license.txt`：协议说明和完整 MIT 协议；申请表中的协议同意项为必选项，同意结果会随申请转发至邮箱。
- `docs/assets/`：校徽和基准构成图；发布时随页面一起部署。

修改收件邮箱时，需要更新表单 `action` 并为新地址重新激活 FormSubmit。实际发布在不同仓库或域名时，JavaScript 会根据当前网站地址设置确认页路径；同时应更新 HTML 中的默认 `_next` 地址以及 GitHub 仓库链接。

当前表单保留直接投递至收件邮箱的 FormSubmit 端点，因此邮箱仍能在 HTML 源码的 `action` 属性中找到。若需要连源码也不出现收件邮箱，完成邮箱确认后，将 FormSubmit 邮件提供的随机字符串端点替换到 `action`；FormSubmit 在服务端将该字符串映射到收件邮箱。不要用 Base64 或前端 JavaScript 拼接代替这种服务端映射。

申请信息不写入 GitHub 仓库，也不保存在访客的浏览器本地存储中。表单内容会经过 FormSubmit 并转发到项目邮箱；页面已提供相应说明和同意选项。

仓库根目录的 `LICENSE` 与网站的 `docs/license.txt` 保持一致，采用 GitHub Choose a License 收录的标准 MIT 文本。其范围为项目原创代码和自行编写的评测内容；第三方财务报告、公开数据集和校徽保留原有权利与条款。

参考：[GitHub Pages 自定义工作流](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)、[FormSubmit 配置与邮箱激活](https://formsubmit.co/)。
