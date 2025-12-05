import os
import time
import shutil
import subprocess
import json
from PIL import Image, ImageEnhance
from rembg import remove, new_session
import pillow_heif
import google.generativeai as genai

# Registrar soporte para HEIC
pillow_heif.register_heif_opener()

# ==========================================
#      CONFIGURACIÓN
# ==========================================

API_KEY_GEMINI = "AIzaSyDQ9XOqDhFqjyxlDi21M9YH3SIZISeSc34"
NOMBRE_MODELO = "gemini-2.5-pro"
NOMBRE_MARCA = "Denim Rosario"
# Tono ajustado para producto nuevo
TONO_COMUNICACION = "profesional, moderno y directo. Enfocado en calidad y tendencia."

CARPETA_ENTRADA = 'entrada'
CARPETA_SALIDA = 'salida'

# --- CONFIGURACIÓN FOTOS (Smart Zoom) ---
ANCHO_FINAL = 800
ALTO_FINAL = 1066
RATIO_OBJETIVO = ANCHO_FINAL / ALTO_FINAL 

# Zoom automático (Corta cabeza/cuello)
FACTOR_CORTAR_ARRIBA = 0.20 
MARGEN_SUPERIOR = 0.0 
MARGEN_INFERIOR = 0.0 

# --- CONFIGURACIÓN VIDEO ---
BITRATE_VIDEO = "1M"       
ANCHO_VIDEO_MAX = 720      
FPS_VIDEO = 30

# ==========================================
#      INICIALIZACIÓN
# ==========================================

session_rembg = new_session()
model = None

if API_KEY_GEMINI:
    try:
        genai.configure(api_key=API_KEY_GEMINI)
        model = genai.GenerativeModel(NOMBRE_MODELO, generation_config={"response_mime_type": "application/json"})
        print(f"✅ IA Conectada: {NOMBRE_MODELO}")
    except Exception as e:
        print(f"⚠️ Error Gemini: {e}")

# ==========================================
#      FUNCIONES AUXILIARES
# ==========================================

def verificar_ffmpeg():
    return shutil.which("ffmpeg") is not None

def aplicar_revelado_simple(img_pil):
    try:
        if img_pil.mode != 'RGB': img_pil = img_pil.convert('RGB')
        img = ImageEnhance.Brightness(img_pil).enhance(1.05)
        img = ImageEnhance.Contrast(img).enhance(1.05)
        img = ImageEnhance.Color(img).enhance(1.10)
        img = ImageEnhance.Sharpness(img).enhance(1.20)
        return img
    except:
        return img_pil

# ==========================================
#      FUNCIONES DE PROCESAMIENTO
# ==========================================

def procesar_video(ruta_in, ruta_out_base):
    try:
        salida_video = ruta_out_base + ".mp4"
        cmd = [
            'ffmpeg', '-i', ruta_in,
            '-vf', f"scale='min({ANCHO_VIDEO_MAX},iw)':-2",
            '-c:v', 'libx264', '-preset', 'slow', '-crf', '23',
            '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart',
            '-y', '-loglevel', 'error', 
            salida_video
        ]
        subprocess.run(cmd, check=True)
        return os.path.getsize(salida_video) / (1024 * 1024)
    except Exception as e:
        print(f"   ❌ Error Video: {e}")
        return None

def smart_zoom_crop(ruta_in, ruta_out):
    try:
        with Image.open(ruta_in) as img_original:
            img = aplicar_revelado_simple(img_original)
            ancho_orig, alto_orig = img.size

            mask = remove(img, session=session_rembg, only_mask=True)
            bbox = mask.getbbox()
            if not bbox: bbox = (0, 0, ancho_orig, alto_orig)

            left, top, right, bottom = bbox

            # Corte Superior
            altura_total = bottom - top
            nuevo_top = top + (altura_total * FACTOR_CORTAR_ARRIBA)
            
            # Recalcular centro
            altura_sujeto = bottom - nuevo_top
            ancho_sujeto = right - left
            centro_x = left + (ancho_sujeto / 2)
            centro_y = nuevo_top + (altura_sujeto / 2)

            # Zoom
            alto_recorte = altura_sujeto * (1 + MARGEN_SUPERIOR + MARGEN_INFERIOR)
            ancho_recorte = alto_recorte * RATIO_OBJETIVO

            if ancho_recorte < ancho_sujeto:
                ancho_recorte = ancho_sujeto
                alto_recorte = ancho_recorte / RATIO_OBJETIVO

            # Coordenadas
            final_left = centro_x - (ancho_recorte / 2)
            final_right = centro_x + (ancho_recorte / 2)
            final_top = centro_y - (alto_recorte / 2)
            final_bottom = centro_y + (alto_recorte / 2)

            # Clamping
            if final_left < 0: final_left = 0
            if final_top < 0: final_top = 0
            if final_right > ancho_orig: final_right = ancho_orig
            if final_bottom > alto_orig: final_bottom = alto_orig

            # Guardar
            img_crop = img.crop((final_left, final_top, final_right, final_bottom))
            img_final = img_crop.resize((ANCHO_FINAL, ALTO_FINAL), Image.Resampling.LANCZOS)
            img_final.save(ruta_out, 'webp', quality=95, optimize=True)
            return os.path.getsize(ruta_out) / 1024

    except Exception as e:
        print(f"❌ Error Foto: {e}")
        return None

def generar_ficha_tecnica_custom(lista_rutas_imagenes):
    """Genera el JSON con la estructura EXACTA de tus inputs."""
    if not model: return None
    try:
        imagenes_pil = [Image.open(ruta) for ruta in lista_rutas_imagenes]
        
        prompt = f"""
        Actúa como el Content Manager de '{NOMBRE_MARCA}'.
        Analiza estas fotos de un NUEVO MODELO de jeans (producto de stock, no vintage).
        
        Tu tarea es completar los campos del sistema de carga.
        IMPORTANTE: No inventes medidas numéricas exactas (cm), pon "A medir" si no lo sabes.
        
        Genera un JSON con estas claves exactas:
        {{
            "nombre_producto": "Título SEO (ej: Jean [Corte] [Color] - Nueva Colección)",
            "descripcion": "Descripción comercial atractiva sobre el calce, la tela y el estilo. Tono {TONO_COMUNICACION}.",
            "detalles_y_medidas": "Texto resumen de los detalles visuales (botones, bolsillos, terminaciones).",
            "categoria": "Jeans",
            "material": "Identificar visualmente (ej: Denim Rígido, Denim con Elastano, etc.)",
            "calce": "Identificar corte (Mom, Skinny, Wide Leg, Cargo, Recto, etc.)",
            "elastizado": "Si/No/Poco (Estimar visualmente por el calce)",
            "tiro": "Alto/Medio/Bajo (Identificar visualmente)",
            "alto_cm": "0", 
            "cintura_cm": "0",
            "tiro_cm": "0",
            "preguntas_frecuentes": [
                {{"pregunta": "...", "respuesta": "..."}},
                {{"pregunta": "...", "respuesta": "..."}}
            ]
        }}
        """
        contenido = [prompt] + imagenes_pil
        response = model.generate_content(contenido)
        return json.loads(response.text.replace("```json", "").replace("```", "").strip())

    except Exception as e:
        print(f"   ⚠️ Error Generando Ficha Técnica: {e}")
        return None

# ==========================================
#      PRINCIPAL (MENÚ FINAL)
# ==========================================

def main():
    os.system('cls' if os.name == 'nt' else 'clear')
    print(f"👖 DENIM ROSARIO - SISTEMA INTEGRAL V2 👖")
    print("------------------------------------------")
    
    if not os.path.exists(CARPETA_ENTRADA):
        os.makedirs(CARPETA_ENTRADA)
        print(f"⚠️ Carpeta '{CARPETA_ENTRADA}' creada.")
        return
    if not os.path.exists(CARPETA_SALIDA): os.makedirs(CARPETA_SALIDA)

    print("Selecciona una opción:")
    print("1. 📸 Procesar FOTOS + Ficha de Producto")
    print("2. 🎬 Comprimir VIDEOS")
    
    opcion = input("\n> Tu elección (1 o 2): ").strip()

    # --- OPCIÓN 1: FOTOS + INPUTS ---
    if opcion == '1':
        print("\n--- MODO FOTOS ---")
        usar_ia = (input("¿Generar inputs para la web con IA? (s/n): ").strip().lower() == 's')
        
        ext_img = ('.jpg', '.jpeg', '.png', '.webp', '.heic')
        archivos_img = [f for f in os.listdir(CARPETA_ENTRADA) if f.lower().endswith(ext_img)]
        
        if not archivos_img:
            print("⚠️ No hay fotos en 'entrada'.")
            return

        print(f"\n🚀 Optimizando {len(archivos_img)} fotos...")
        imgs_procesadas_ok = []

        for img in archivos_img:
            ruta_in = os.path.join(CARPETA_ENTRADA, img)
            nombre_out = os.path.splitext(img)[0]
            ruta_out = os.path.join(CARPETA_SALIDA, nombre_out + ".webp")
            
            print(f"   > {img}...", end="")
            kb = smart_zoom_crop(ruta_in, ruta_out)
            if kb:
                print(f" ✅ OK")
                imgs_procesadas_ok.append(ruta_out)
            else:
                print(" ❌ Error")
        
        if usar_ia and imgs_procesadas_ok:
            print("\n--- 🧠 COMPLETANDO INPUTS (IA) ---")
            print("   Analizando producto...")
            datos = generar_ficha_tecnica_custom(imgs_procesadas_ok)
            
            if datos:
                ruta_json = os.path.join(CARPETA_SALIDA, "producto_inputs.json")
                with open(ruta_json, 'w', encoding='utf-8') as f:
                    json.dump(datos, f, ensure_ascii=False, indent=4)
                print("   ✅ ¡DATOS GENERADOS! (producto_inputs.json)")
                print(f"      Producto: {datos.get('nombre_producto')}")
                print(f"      Calce detectado: {datos.get('calce')}")
            else:
                print("   ❌ Falló la IA.")

    # --- OPCIÓN 2: VIDEOS ---
    elif opcion == '2':
        print("\n--- MODO VIDEO ---")
        if not verificar_ffmpeg():
            print("❌ Error: Falta FFmpeg.")
            return

        ext_vid = ('.mp4', '.mov', '.avi', '.mkv')
        archivos_vid = [f for f in os.listdir(CARPETA_ENTRADA) if f.lower().endswith(ext_vid)]
        
        if not archivos_vid:
            print("⚠️ No hay videos en 'entrada'.")
            return

        print(f"\n🚀 Comprimiendo {len(archivos_vid)} videos...")
        for vid in archivos_vid:
            ruta_in = os.path.join(CARPETA_ENTRADA, vid)
            ruta_out_base = os.path.join(CARPETA_SALIDA, os.path.splitext(vid)[0])
            print(f"   > {vid}...", end="")
            mb = procesar_video(ruta_in, ruta_out_base)
            if mb: print(f" ✅ Listo ({mb:.1f}MB)")
            else: print(" ❌ Error")

    else:
        print("\n⚠️ Opción no válida.")

    print("\n✨ ¡Listo! Revisá la carpeta 'salida'.")
    input("Enter para salir...")

if __name__ == "__main__":
    main()