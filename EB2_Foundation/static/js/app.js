// Shortcuts: the arrows scroll the row, and the menu button shows or hides it on a phone
(function () {
  var row = document.getElementById("shortcutsRow");
  var bar = document.getElementById("shortcuts");
  if (!row || !bar) { return; }
  var left = document.getElementById("shortcutsLeft");
  var right = document.getElementById("shortcutsRight");
  var toggle = document.getElementById("shortcutsToggle");
  if (left) { left.addEventListener("click", function () { row.scrollBy({ left: -150 }); }); }
  if (right) { right.addEventListener("click", function () { row.scrollBy({ left: 150 }); }); }
  if (toggle) { toggle.addEventListener("click", function () { bar.classList.toggle("is-hidden"); }); }
})();

// Password boxes: the eye button shows or hides what was typed
document.querySelectorAll("[data-show-password]").forEach(function (button) {
  button.addEventListener("click", function () {
    var field = document.getElementById(button.dataset.showPassword);
    field.type = field.type === "password" ? "text" : "password";
  });
});

// Researcher page: the two tabs, and the study chooser that picks which study's numbers show
(function () {
  var tabs = document.querySelectorAll(".tab-switch button");
  if (!tabs.length) { return; }
  var panels = { overview: document.getElementById("panelOverview"), manage: document.getElementById("panelManage") };
  var chooser = document.getElementById("studyField");
  var select = document.getElementById("studySelect");

  function showTab(name) {
    if (!panels[name]) { name = "overview"; }
    Object.keys(panels).forEach(function (key) { panels[key].hidden = key !== name; });
    tabs.forEach(function (tab) { tab.classList.toggle("on", tab.dataset.tab === name); });
    if (chooser) { chooser.hidden = name !== "overview"; }
    history.replaceState(null, "", "#" + name);
  }

  function showStudy() {
    if (!select) { return; }
    document.querySelectorAll(".study-block").forEach(function (block) { block.hidden = block.dataset.study !== select.value; });
  }

  tabs.forEach(function (tab) { tab.addEventListener("click", function () { showTab(tab.dataset.tab); }); });
  if (select) { select.addEventListener("change", showStudy); showStudy(); }
  var start = document.querySelector("[data-start]");
  showTab(location.hash.replace("#", "") || (start && start.dataset.start) || "overview");
  window.addEventListener("hashchange", function () { showTab(location.hash.replace("#", "")); });
})();

// Confirm box: a button marked data-confirm asks "are you sure?" first
(function () {
  var box = document.getElementById("confirmBox");
  if (!box || !box.showModal) { return; }
  var pending = null;
  document.querySelectorAll("[data-confirm]").forEach(function (button) {
    button.addEventListener("click", function (event) {
      event.preventDefault();
      pending = button;
      document.getElementById("confirmText").textContent = button.dataset.confirm;
      document.getElementById("confirmYes").textContent = button.dataset.confirmYes || "Yes";
      box.showModal();
    });
  });
  document.getElementById("confirmNo").addEventListener("click", function () { pending = null; box.close(); });
  document.getElementById("confirmYes").addEventListener("click", function () {
    var button = pending;
    pending = null;
    box.close();
    if (button) { button.form.requestSubmit(button); }
  });
})();
