# Mapas Sísmicos — Android

Repositorio privado para compilar y verificar la adaptación Android de Mapas Sísmicos v36.

## Importar el proyecto
Sube a la raíz del repositorio el archivo `mapas_sismicos_android_ci_v36.zip` sin descomprimir. El flujo de GitHub Actions lo extrae durante la compilación; no es necesario subir los archivos uno a uno.

## Pruebas
El workflow `Android APK: compilar y comprobar` ejecuta las pruebas Python del motor geográfico, intenta crear la APK con Buildozer y ejecuta pruebas en emuladores Android 10 (API 29) y Android 14 (API 34).

**Una compilación satisfactoria no basta para afirmar que la APK funciona.** Solo el artefacto `MAPAS-SISMICOS-APK-PROBADA-ANDROID10-Y-14` al final del flujo significa que completó las pruebas automáticas previstas. Aun así, se requieren pruebas en dispositivos físicos para verificar compatibilidad y rendimiento.

No almacenes contraseñas, claves de API ni archivos de datos personales en este repositorio.
