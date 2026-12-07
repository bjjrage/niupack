# Discovery: diagnóstico y corrección

Fecha: 7 de diciembre de 2026. Rama: `codex/visibility-discovery`.
Base: `9cf5d78`, commit publicado en `niupack-os.vercel.app` según Vercel.

## Causa verificada

La página pública devolvió HTTP 200 con `User-Agent: NIU-Intelligence-OS/1.0`.
Con el identificador anterior, `Mozilla/5.0 (compatible; NIU-Intelligence-OS/1.0; +https://niupack.com.py/)`, la conexión terminó con `UND_ERR_SOCKET` (`other side closed`).
El auditor convertía esa respuesta ausente en un HTML vacío y generaba falsos faltantes SEO.

La corrección usa el identificador simple en las tres consultas, evita caché y mantiene un límite de 10 segundos. Los controles dependientes de una respuesta ausente o de un documento de error quedan **sin comprobar**. Las instrucciones de agregar etiquetas aparecen únicamente cuando se pudo analizar HTML. El permiso declarado por robots se muestra separado de la accesibilidad HTTP. Ya no se afirma que un dominio alternativo no esté publicado sin consultarlo.

## Validación ejecutada

- 12 pruebas Vitest: lectura válida, campos realmente ausentes, timeout, fallo de conexión, HTTP 403/500, respuesta JSON 200, robots/sitemap inaccesibles, canonical del mismo dominio, alt decorativo y renderizado de controles sin comprobar.
- `tsc --noEmit` y `git diff --check`.
- Navegador local con el componente real, sus estilos y consultas a la web pública: HTTP 200, título, descripción, 1 H1, Organization, WebSite, 43 imágenes y 0 atributos alt ausentes.
- Botón «Ejecutar análisis»: realizó otra consulta y actualizó la hora del análisis.
- La vista local de revisión renderiza el componente de Discovery; no sustituye ni prueba la autenticación del OS completo.

## Ajustes pendientes en la web pública

`https://niupack.com.py/` redirige a `https://www.niupack.com.py/`. La web responde con servidor nginx y no se identificó como un despliegue accesible del conector Vercel. Los HTML del repositorio apuntan todavía a GitHub Pages, por lo que no se debe publicar esa copia sobre la web actual sin identificar su fuente.

Los tres avisos restantes comparten una inconsistencia de dominio:

| Archivo público | Ajuste concreto |
| --- | --- |
| `index.html` | Canonical: `https://www.niupack.com.py/` |
| `pt.html` | Canonical: `https://www.niupack.com.py/pt.html` |
| `en.html` | Canonical: `https://www.niupack.com.py/en.html` |
| Los tres HTML | Alinear las URL de hreflang y JSON-LD con el mismo dominio final, conservando rutas e idiomas |
| `robots.txt` | `Sitemap: https://www.niupack.com.py/sitemap.xml` |
| `sitemap.xml` | `<loc>` con `https://www.niupack.com.py/`, `https://www.niupack.com.py/pt.html` y `https://www.niupack.com.py/en.html` |

El auditor sigue mostrando estas diferencias; no las oculta equiparando dominios sin comprobarlos. Una declaración de sitemap en otro host no es inválida por sí misma: aquí el ajuste recomendado es alinear las URL con el destino final observado. Referencia: [especificación de robots y Sitemap](https://developers.google.com/crawling/docs/robots-txt/robots-txt-spec).

## Publicación

No se publicó ningún cambio, no se modificaron datos del OS y no se accedió a Odoo. Para publicar el arreglo del auditor, usar el proyecto `niupack-os`, con base en la versión publicada indicada arriba. Para corregir los archivos de la web pública hace falta identificar su repositorio o acceso al hosting actual; son una publicación distinta.
