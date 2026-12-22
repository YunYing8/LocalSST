# Tiburoncin - actualizaciones

Version publicada 1.0.1.

Para una instalacion existente, descargar Activar_actualizaciones.zip y seguir LEEME_ACTUALIZAR.txt.

El actualizador conserva data, src/config.py, firmas, plantillas y documentos. Solo aplica las rutas de codigo e iconos declaradas en actualizacion.json.

Requiere Python 3.11+ y el entorno .venv preparado. Ollama es opcional y se configura por equipo.

## 1.4.0: Google Drive directo
Inicio de sesión y selección de carpeta en Configuración. Requiere el componente Google del instalador privado 1.4.0 una vez; las actualizaciones de código no instalan bibliotecas ni cuentas. El cliente OAuth se entrega por separado en el paquete privado. No publicar configuraciones OAuth, tokens o firmas. Versiones de firmas inmutables; conflictos simultáneos conservan todas las copias.
