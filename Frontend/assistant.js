// Live assistant UI: activity indicator, permission questions, reminders.
$(document).ready(function () {
  function showActivity(what) {
    $("#activityText").text(what === "thinking" ? "" : what); // the big word under the orb says that
    $("#activity").prop("hidden", false);
  }
  function hideActivity() {
    $("#activity").prop("hidden", true);
    window.endSteps();
    if ($("#Orb").hasClass("is-thinking")) {
      window.setVoiceState("");
    }
  }

  function showConfirm(question) {
    $("#confirmText").text(question);
    $("#confirmBox").prop("hidden", false);
    $("#confirmNo").trigger("focus"); // a stray Enter must not approve anything
  }
  function hideConfirm() {
    $("#confirmBox").prop("hidden", true);
  }
  function answer(yes) {
    eel.confirm_answer(yes);
    hideConfirm();
  }
  $("#confirmYes").on("click", () => answer(true));
  $("#confirmNo").on("click", () => answer(false));

  function showReminder(message) {
    const toast = $('<div class="hd-toast" role="alert"></div>').text("⏰ " + message);
    const close = $('<button type="button" aria-label="Dismiss">✕</button>').on("click", () => toast.remove());
    $("#toasts").append(toast.append(close));
  }

  eel.expose(showActivity, "showActivity");
  eel.expose(hideActivity, "hideActivity");
  eel.expose(showConfirm, "showConfirm");
  eel.expose(hideConfirm, "hideConfirm");
  eel.expose(showReminder, "showReminder");

  $("#stopBtn").on("click", () => eel.stop_assistant());
});
