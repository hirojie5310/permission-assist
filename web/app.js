"use strict";
const el = id => document.getElementById(id);
const node = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
const checked = id => Array.from(el(id).querySelectorAll("input:checked"), input => input.value);
const results = {};
let mode = "ask";

const previewDialog = el("preview");
el("closePreview").onclick = () => previewDialog.close();
previewDialog.onclose = () => {
  el("previewBody").textContent = "";
  el("previewName").textContent = "";
};

async function fileText(file) {
  if (file.size > 8*1024*1024) throw Error("ファイルが8 MBを超えています。");
  const buffer = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8",{fatal:true}).decode(buffer);
  } catch { throw Error(file.name + " をUTF-8で保存してください。"); }
}

async function openPreview(role, caption, item) {
  el("previewRole").textContent = role === "source" ? "検索文書の全文" : el(role).labels[0].textContent;
  el("previewName").textContent = caption;
  const body = node("pre","読み込んでいます…");
  body.id = "previewBody";
  body.tabIndex = 0;
  body.setAttribute("aria-live","polite");
  el("previewBody").replaceWith(body);
  previewDialog.showModal();
  try {
    const text = role === "source" || typeof item === "string"
      ? (await request("/preview", {method:"POST", headers:{"Content-Type":"application/json"},
          body:JSON.stringify(role === "source" ? {role, token:item} :
            {role, business:item.split("/")[0], path:item})})).text
      : await fileText(item);
    if (!text.trim() || text.includes("\0")) throw Error("書類の本文を確認してください。");
    body.textContent = text;
  } catch (error) {
    body.textContent = error.message;
    body.className = "error";
  }
}

function refreshPreviews(list, role) {
  const container = el(role + "Preview");
  container.replaceChildren();
  for (const item of [...checked(list), ...el(role).files]) {
    const caption = typeof item === "string" ? item.replace(/\/(instructions|submissions)\//," ／ ") : "端末 ／ " + item.name;
    const button = node("button");
    button.type = "button";
    button.setAttribute("aria-haspopup","dialog");
    button.append(node("span",caption),node("strong","内容を確認"));
    button.onclick = () => openPreview(role, caption, item);
    container.append(button);
  }
}

for (const [list,role] of [["instructionList","instructions"],["noticeList","notices"]]) {
  el(list).onchange = el(role).onchange = () => refreshPreviews(list, role);
}

function status(text, style = "") {
  el("status").textContent = text;
  el("status").className = style;
}

function reviewDocuments(result) {
  const groups = new Map();
  result.sources.forEach((text, i) => {
    const ref = result.references?.[i] || {};
    const path = ref.path || text.split("\n",1)[0].replace(/^path: /,"");
    if (!groups.has(path)) groups.set(path, {ref, hits:[]});
    groups.get(path).hits.push({text:ref.excerpt || text, number:i+1, location:ref.location});
  });
  const panel = node("details");
  panel.className = "retrieved";
  panel.open = groups.size <= 5;
  panel.append(node("summary", "検索で抽出した文書　" + groups.size + "件 ／ 該当箇所 " + result.sources.length + "件"));
  if (!result.references) panel.append(node("p","全文を確認するには、Webサーバーを再起動して再度審査してください。"));
  for (const [path, {ref,hits}] of groups) {
    const card = node("div"), row = node("div");
    row.className = "row";
    const name = ref.name || path.split(/[\\/]/).pop();
    row.append(node("strong", ref.title || name));
    if (ref.token) {
      const button = node("button", "全文を確認");
      button.type = "button";
      button.setAttribute("aria-haspopup","dialog");
      button.onclick = () => openPreview("source", name, ref.token);
      row.append(button);
    }
    card.append(row, node("small",path));
    for (const hit of hits) {
      const details = node("details");
      details.append(node("summary", "Source " + hit.number + "　" + (hit.location || "該当箇所を確認")),
                     node("pre",hit.text));
      card.append(details);
    }
    panel.append(card);
  }
  return panel;
}

function show() {
  const review = mode === "review";
  for (const id of ["ask","review"]) el(id).setAttribute("aria-pressed", id === mode);
  el("query").hidden = review;
  el("documents").hidden = !review;
  el("scope").textContent = review ? "1件以上選択" : "未選択で全業務を検索";
  el("run").textContent = review ? "審査を実行" : "質問する";
  el("title").textContent = review ? "審査結果" : "回答";
  const out = el("output"), result = results[mode];
  out.replaceChildren();
  el("copy").hidden = !result;
  el("copy").textContent = "結果をコピー";
  if (!result) {
    status(review ? "業務・審査指示書・申請書類を選んで審査を実行してください。" : "質問を送信すると、回答と参照資料がここに表示されます。");
    return;
  }
  status(review && !result.sources.length ? "検索結果がないため、指定書類のみで審査しました。" : "");
  out.append(node("p", result.info));
  if (review && result.sources.length) out.append(reviewDocuments(result));
  out.append(node("pre", result.answer));
  if (review) return;
  if (result.sources.length) out.append(node("strong", "参照資料（" + result.sources.length + "件）"));
  result.sources.forEach((text,i) => {
    const details = document.createElement("details");
    const path = text.split("\n")[0].split(/[\\/]/).pop();
    details.append(node("summary","Source " + (i+1) + "　" + path),node("pre",text));
    out.append(details);
  });
}

function choice(id, value, caption = value) {
  const label = document.createElement("label");
  label.className = "choice";
  label.append(Object.assign(document.createElement("input"), {type:"checkbox", value}), caption);
  el(id).append(label);
}

async function request(path, init) {
  const response = await fetch(path, init);
  const data = await response.json();
  if (path === "/preview" && [403,404].includes(response.status) && !data.error) {
    throw Error("書類の確認を受け付けられませんでした。Webサーバーを再起動し、起動時に表示されるURLから画面を開き直してください。");
  }
  if (!response.ok) throw Error(data.error || "リクエストを確認してください。");
  return data;
}

async function documents(list, files) {
  const items = checked(list);
  for (const file of el(files).files) {
    items.push({name:file.name, text:await fileText(file)});
  }
  if (!items.length) throw Error("審査指示書と申請書類をそれぞれ選択してください。");
  return items;
}

document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  const data = {mode, businesses:checked("businesses"), model:el("model").value.trim(),
    topK:el("limit").valueAsNumber, keyword:el("keyword").checked};
  delete results[mode];
  show();
  for (const id of ["controls","ask","review"]) el(id).disabled = true;
  try {
    let info = [data.businesses.join("・") || "全業務", data.model];
    if (mode === "ask") {
      data.question = el("question").value.trim();
      if (!data.question) throw Error("質問を入力してください。");
      info.push(data.question);
    } else {
      if (!data.businesses.length) throw Error("業務を選択してください。");
      data.instructions = await documents("instructionList","instructions");
      data.notices = await documents("noticeList","notices");
      for (const items of [data.instructions,data.notices]) info.push(items.map(x=>x.name || x).join("、"));
    }
    status("資料の検索と回答生成を実行中です。数分かかる場合があります。","busy");
    if (matchMedia("(max-width:780px)").matches) el("title").scrollIntoView({block:"start"});
    const result = await request("/run",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    results[mode] = {...result, info:info.join(" ｜ ")};
    show();
  } catch (error) {
    status(error.message,"error");
    if (matchMedia("(max-width:780px)").matches) el("status").scrollIntoView({block:"nearest"});
  }
  finally { for (const id of ["controls","ask","review"]) el(id).disabled = false; }
};

el("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(results[mode].answer);
    el("copy").textContent = "コピーしました";
  } catch { el("copy").textContent = "本文を選択してコピーしてください"; }
};
request("/options").then(data => {
  el("host").textContent = "Ollama　" + data.host;
  if (data.fixedModel) {
    el("model").readOnly = true;
    el("host").textContent = "LAN 接続 ｜ " + data.models[0];
  }
  data.businesses.forEach(name => choice("businesses", name));
  if (!data.businesses.length) el("businesses").textContent = "業務フォルダに資料を追加して再読み込みしてください。";
  function refreshFiles() {
    const selected = checked("businesses");
    for (const [id, paths] of [["instructionList",data.instructions],["noticeList",data.submissions]]) {
      const previous = checked(id);
      const list = el(id);
      list.replaceChildren();
      for (const path of paths) {
        const [business, , ...parts] = path.split("/");
        if (!selected.includes(business)) continue;
        choice(id, path, business + " ／ " + parts.join("/"));
      }
      for (const input of list.querySelectorAll("input")) input.checked = previous.includes(input.value);
      refreshPreviews(id, id === "instructionList" ? "instructions" : "notices");
      if (!list.childElementCount) list.append(node("p", selected.length ?
        "この業務に登録された書類はありません。端末から選択できます。" : "業務を選ぶと候補が表示されます。"));
    }
  }
  el("businesses").onchange = refreshFiles;
  refreshFiles();
  data.models.forEach(name => el("models").append(new Option(name,name)));
  el("model").value = data.models[0];
  el("limit").value = Math.min(50, data.topK);
  for (const id of ["ask","review"]) el(id).onclick = () => {mode = id; show();};
  el("controls").disabled = false;
  show();
}).catch(error => status(error.message,"error"));
