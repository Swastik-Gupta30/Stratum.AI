// app.js – tiny demo interactivity for the static UI

document.addEventListener('DOMContentLoaded', () => {
  const modal = document.getElementById('modal');
  const closeBtn = document.getElementById('closeBtn');
  const viewBtns = document.querySelectorAll('button[id^="viewBtn"]');

  // Open modal when any "View Details" button is clicked
  viewBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      modal.setAttribute('aria-hidden', 'false');
    });
  });

  // Close modal
  closeBtn.addEventListener('click', () => {
    modal.setAttribute('aria-hidden', 'true');
  });

  // Close on backdrop click
  modal.addEventListener('click', e => {
    if (e.target === modal) {
      modal.setAttribute('aria-hidden', 'true');
    }
  });
});
