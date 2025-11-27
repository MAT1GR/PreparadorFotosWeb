import os
import time
import shutil
import subprocess
from PIL import Image, ImageEnhance
from rembg import remove, new_session
import pillow_heif

# Registrar soporte para HEIC
pillow_heif.register_heif_opener()

# --- CONFIGURACIÓN GENERAL ---
CARPETA_ENTRADA = 'entrada'
CARPETA_SALIDA = 'salida'
PESO_MAXIMO_KB = 300

# --- CONFIGURACIÓN IMAGEN ---
ANCHO_FINAL = 800
ALTO_FINAL = 1066
OCUPACION_PRODUCTO = 0.95
FONDO_BLANCO = True

# --- CONFIGURACIÓN VIDEO ---
BITRATE_VIDEO = "750k"
ANCHO_VIDEO_MAX = 720
# ---------------------------

# Inicializar sesión de rembg una sola vez para velocidad
session_rembg = new_session()

def limpiar_consola():
    os.system('cls' if os.name == 'nt' else 'clear')

def verificar_ffmpeg():
    return shutil.which("ffmpeg") is not None

# --- REVELADO NATURAL ---
def aplicar_revelado_natural(img_pil):
    """Aplica mejoras sutiles de luz y color automáticamente."""
    try:
        if img_pil.mode == 'RGBA':
            r, g, b, a = img_pil.split()
            img_rgb = Image.merge('RGB', (r, g, b))
            has_alpha = True
        else:
            img_rgb = img_pil.convert('RGB')
            has_alpha = False
            a = None

        enhancer_b = ImageEnhance.Brightness(img_rgb)
        img_rgb = enhancer_b.enhance(1.03)
        enhancer_c = ImageEnhance.Contrast(img_rgb)
        img_rgb = enhancer_c.enhance(1.05)
        enhancer_col = ImageEnhance.Color(img_rgb)
        img_rgb = enhancer_col.enhance(1.05)
        enhancer_s = ImageEnhance.Sharpness(img_rgb)
        img_rgb = enhancer_s.enhance(1.15)

        if has_alpha:
            r_new, g_new, b_new = img_rgb.split()
            img_final = Image.merge('RGBA', (r_new, g_new, b_new, a))
        else:
            img_final = img_rgb.convert('RGBA')
        return img_final
    except Exception:
        return img_pil

# --------------------------------------------------

def procesar_video(ruta_entrada, ruta_salida_base):
    try:
        salida_video = ruta_salida_base + ".webm"
        salida_poster = ruta_salida_base + ".webp"

        cmd_video = [
            'ffmpeg', '-i', ruta_entrada,
            '-c:v', 'libvpx-vp9', '-b:v', BITRATE_VIDEO, '-an',
            '-vf', f"scale='min({ANCHO_VIDEO_MAX},iw)':-2",
            '-y', '-loglevel', 'error', salida_video
        ]
        cmd_poster = [
            'ffmpeg', '-i', ruta_entrada, '-vframes', '1',
            '-vf', f"scale='min({ANCHO_VIDEO_MAX},iw)':-2",
            '-y', '-loglevel', 'error', salida_poster
        ]
        subprocess.run(cmd_video, check=True)
        subprocess.run(cmd_poster, check=True)
        peso_mb = os.path.getsize(salida_video) / (1024 * 1024)
        return peso_mb, salida_video, salida_poster
    except Exception:
        return None, None, None

def procesar_imagen(ruta_entrada, ruta_salida, borrar_fondo, es_jean):
    try:
        with Image.open(ruta_entrada) as img:
            if img.mode != 'RGBA':
                img = img.convert('RGBA')

            # 1. APLICAR REVELADO (SIEMPRE)
            img = aplicar_revelado_natural(img)

            # 2. LOGICA DE SELECCIÓN Y RECORTE
            img_para_redimensionar = None

            if borrar_fondo:
                # CASO A: Borrar fondo -> La IA recorta y devuelve la persona transparente
                img_para_redimensionar = remove(img, session=session_rembg)
                
                # Recortamos el aire transparente sobrante
                bbox = img_para_redimensionar.getbbox()
                if bbox:
                    img_para_redimensionar = img_para_redimensionar.crop(bbox)

            else:
                # CASO B: MANTENER FONDO -> Usamos la IA solo para encontrar coordenadas
                # Obtenemos solo la máscara (silueta blanca sobre fondo negro)
                mask = remove(img, session=session_rembg, only_mask=True)
                
                # Obtenemos la caja (bbox) de la silueta
                bbox = mask.getbbox()
                
                if bbox:
                    # CORRECCIÓN: Recortamos la imagen ORIGINAL (img) usando la caja de la máscara
                    img_para_redimensionar = img.crop(bbox)
                else:
                    # Si falla la detección, usamos la imagen completa
                    img_para_redimensionar = img

            # --- A PARTIR DE AQUI ES IGUAL PARA AMBOS CASOS ---
            # Tenemos 'img_para_redimensionar' que es el sujeto (con o sin fondo) recortado al ras.

            ancho_actual, alto_actual = img_para_redimensionar.size

            # 3. CALCULAR RATIO
            if borrar_fondo or es_jean:
                # CONTAIN: Que entre todo el recorte
                ancho_objetivo = ANCHO_FINAL * OCUPACION_PRODUCTO
                alto_objetivo = ALTO_FINAL * OCUPACION_PRODUCTO
                ratio = min(ancho_objetivo / ancho_actual, alto_objetivo / alto_actual)
            else:
                # COVER: Que llene todo el lienzo (puede cortar un poco los bordes del recorte)
                ratio = max(ANCHO_FINAL / ancho_actual, ALTO_FINAL / alto_actual)

            # 4. REDIMENSIONAR
            nuevo_ancho = int(ancho_actual * ratio)
            nuevo_alto = int(alto_actual * ratio)
            img_final = img_para_redimensionar.resize((nuevo_ancho, nuevo_alto), Image.Resampling.LANCZOS)

            # 5. PEGAR CENTRADO EN LIENZO
            if FONDO_BLANCO:
                lienzo = Image.new("RGB", (ANCHO_FINAL, ALTO_FINAL), (255, 255, 255))
            else:
                lienzo = Image.new("RGBA", (ANCHO_FINAL, ALTO_FINAL), (0, 0, 0, 0))

            pos_x = (ANCHO_FINAL - nuevo_ancho) // 2
            pos_y = (ALTO_FINAL - nuevo_alto) // 2

            if FONDO_BLANCO and img_final.mode == 'RGBA':
                lienzo.paste(img_final, (pos_x, pos_y), img_final)
            else:
                lienzo.paste(img_final, (pos_x, pos_y))

            # 6. GUARDAR
            calidad = 95
            paso = 5
            while True:
                lienzo.save(ruta_salida, 'webp', quality=calidad, optimize=True)
                peso_actual = os.path.getsize(ruta_salida) / 1024
                if peso_actual <= PESO_MAXIMO_KB or calidad <= 20:
                    return peso_actual, calidad
                calidad -= paso

    except Exception as e:
        print(f"\n❌ Error interno procesando imagen: {e}")
        return None, None

def main():
    limpiar_consola()
    print("=========================================")
    print("  OPTIMIZADOR: CENTRADO CORREGIDO        ")
    print("=========================================\n")

    tiene_ffmpeg = verificar_ffmpeg()
    
    print("¿QUÉ VAS A PROCESAR HOY?")
    print("1. 📸 Solo FOTOS")
    print("2. 🎬 Solo VIDEOS")
    print("3. 🚀 TODO (Mezclado)")
    opcion_tipo = input("\n> Elige (1/2/3): ").strip()

    procesar_fotos = opcion_tipo in ['1', '3']
    procesar_videos = opcion_tipo in ['2', '3']

    borrar_global = False
    es_jean_global = False
    modo_manual_fotos = False

    if procesar_fotos:
        print("\n--- MODO FOTOS ---")
        print("1. ✋ Manual")
        print("2. 🚀 Automático")
        modo_fotos = input("> Elige (1/2): ").strip()

        if modo_fotos == '2':
            print("\n   [AUTO] Configuración:")
            rta = input("   1. ¿Quitar fondo (Fondo Blanco)? (s/n): ").strip().lower()
            borrar_global = (rta == 's')
            
            print("   2. ¿Tipo de recorte?")
            print("      [s] Producto Entero (Que entre todo)")
            print("      [n] Foto Completa (Llenar pantalla)")
            rta = input("      > Elegir (s/n): ").strip().lower()
            es_jean_global = (rta == 's')
        else:
            modo_manual_fotos = True

    if not os.path.exists(CARPETA_ENTRADA):
        os.makedirs(CARPETA_ENTRADA)
        print(f"\n⚠️ Crea la carpeta '{CARPETA_ENTRADA}' y pon los archivos.")
        return
    if not os.path.exists(CARPETA_SALIDA): os.makedirs(CARPETA_SALIDA)

    ext_img = ('.png', '.jpg', '.jpeg', '.webp', '.heic')
    ext_vid = ('.mp4', '.mov', '.avi', '.mkv')
    archivos = os.listdir(CARPETA_ENTRADA)
    archivos_validos = [f for f in archivos if (procesar_fotos and f.lower().endswith(ext_img)) or (procesar_videos and f.lower().endswith(ext_vid))]

    if not archivos_validos:
        print(f"\n⚠️ No hay archivos válidos en '{CARPETA_ENTRADA}'.")
        return

    print(f"\n🚀 Procesando {len(archivos_validos)} archivos...\n")

    for i, nombre in enumerate(archivos_validos, 1):
        print(f"[{i}/{len(archivos_validos)}] {nombre}")
        ruta_in = os.path.join(CARPETA_ENTRADA, nombre)
        nombre_base = os.path.splitext(nombre)[0]
        ruta_out_base = os.path.join(CARPETA_SALIDA, nombre_base)

        if nombre.lower().endswith(ext_vid) and procesar_videos and tiene_ffmpeg:
            print("   🎬 Procesando VIDEO...")
            peso, vid, post = procesar_video(ruta_in, ruta_out_base)
            if peso: print(f"   ✅ Video listo: {peso:.2f}MB")
        elif procesar_fotos and nombre.lower().endswith(ext_img):
            borrar = borrar_global
            es_jean = es_jean_global
            if modo_manual_fotos:
                borrar = (input("   ¿Quitar fondo? (s/n): ").lower() == 's')
                es_jean = (input("   ¿Producto Entero? (s/n): ").lower() == 's')

            ruta_out_img = ruta_out_base + ".webp"
            peso, cal = procesar_imagen(ruta_in, ruta_out_img, borrar, es_jean)
            if peso:
                print("   ✅ Foto terminada.")
            else:
                print("   ❌ Error en foto")
        print("-" * 30)

    print("\n✨ ¡Proceso finalizado!")
    input("Enter para salir...")

if __name__ == "__main__":
    main()