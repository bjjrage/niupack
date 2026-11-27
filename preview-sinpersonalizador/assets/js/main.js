document.addEventListener('DOMContentLoaded', function () {

  // Cierra el menú mobile al hacer click en un enlace interno.
  document.querySelectorAll('#mainNavbar a[href^="#"]').forEach(function (link) {
    link.addEventListener('click', function () {
      if (link.hasAttribute('data-bs-toggle')) return;
      const navbar = document.getElementById('mainNavbar');

      if (navbar && navbar.classList.contains('show')) {
        bootstrap.Collapse.getOrCreateInstance(navbar).hide();
      }
    });
  });

  // Marca la sección activa en el menú.
  const sections = document.querySelectorAll('main section[id]');
  const navLinks = document.querySelectorAll('.navbar .nav-link[href^="#"]');

  function updateActiveLink() {
    let current = '';

    sections.forEach(function (section) {
      const top = section.offsetTop - 140;

      if (window.scrollY >= top) {
        current = section.getAttribute('id');
      }
    });

    navLinks.forEach(function (link) {
      link.classList.remove('active');

      if (link.getAttribute('href') === '#' + current) {
        link.classList.add('active');
      }
    });
  }

  window.addEventListener('scroll', updateActiveLink);
  updateActiveLink();


});
