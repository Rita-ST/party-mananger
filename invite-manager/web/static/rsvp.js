// JavaScript runs in the GUEST's browser, not on our server.
// It only makes the form nicer. The server checks everything again,
// because anyone can turn JS off or send fake requests.
//
// LESSON (event-driven, again!): the browser is fully event-driven.
// We don't loop and check the form; we say "when X happens, run this".

const form = document.getElementById("rsvp-form");

if (form) {
  const coming = document.getElementById("coming-fields");
  const sizeInput = form.querySelector("[name=party_size]");
  const hint = document.getElementById("diet-hint");

  function update() {
    const status = form.querySelector("[name=status]:checked")?.value;
    coming.hidden = status === "declined";          // no food questions if not coming

    const totalDiets = [...form.querySelectorAll(".diet")]
      .reduce((sum, el) => sum + (parseInt(el.value, 10) || 0), 0);
    const tooMany = totalDiets > (parseInt(sizeInput.value, 10) || 0);
    hint.hidden = !tooMany;
    form.querySelector("button").disabled = tooMany && !coming.hidden;
  }

  form.addEventListener("change", update);   // event: a field changed
  form.addEventListener("input", update);    // event: user is typing
  update();
}
