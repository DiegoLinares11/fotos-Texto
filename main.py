from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
import pytesseract
import re
import io
from typing import Optional
import logging

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Label OCR API",
    description="API para extraer información de etiquetas de cajas usando OCR",
    version="1.0.0"
)

# Configurar CORS para permitir requests desde cualquier origen
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def detect_and_crop_label(image: Image.Image) -> Image.Image:
    """
    Detecta automáticamente la etiqueta blanca y la recorta
    """
    import cv2
    import numpy as np
    
    # Convertir PIL a OpenCV
    img_array = np.array(image)
    if len(img_array.shape) == 3:
        img_cv = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
    else:
        img_cv = img_array
    
    # Convertir a escala de grises
    gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY) if len(img_cv.shape) == 3 else img_cv
    
    # Aplicar blur para reducir ruido
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    
    # Detectar bordes
    edges = cv2.Canny(blurred, 50, 150)
    
    # Encontrar contornos
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    if contours:
        # Encontrar el contorno más grande que sea rectangular
        best_contour = None
        max_area = 0
        
        for contour in contours:
            area = cv2.contourArea(contour)
            # Filtrar contornos muy pequeños (menos del 5% de la imagen)
            if area < (image.width * image.height * 0.05):
                continue
                
            # Aproximar el contorno a un polígono
            peri = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
            
            # Si es aproximadamente rectangular (4 lados)
            if len(approx) >= 4 and area > max_area:
                max_area = area
                best_contour = contour
        
        if best_contour is not None:
            # Obtener el rectángulo delimitador
            x, y, w, h = cv2.boundingRect(best_contour)
            
            # Agregar un pequeño margen
            margin = 10
            x = max(0, x - margin)
            y = max(0, y - margin)
            w = min(img_cv.shape[1] - x, w + 2 * margin)
            h = min(img_cv.shape[0] - y, h + 2 * margin)
            
            # Recortar la región
            cropped = img_cv[y:y+h, x:x+w]
            
            # Convertir de vuelta a PIL
            if len(cropped.shape) == 3:
                cropped_rgb = cv2.cvtColor(cropped, cv2.COLOR_BGR2RGB)
            else:
                cropped_rgb = cropped
            
            return Image.fromarray(cropped_rgb)
    
    # Si no se detectó nada, devolver la imagen original
    return image

def preprocess_image(image: Image.Image) -> Image.Image:
    """
    Preprocesa la imagen para mejorar la precisión del OCR
    """
    from PIL import ImageEnhance, ImageFilter
    import numpy as np
    
    # PASO 1: Intentar detectar y recortar la etiqueta
    try:
        image = detect_and_crop_label(image)
        logger.info("Etiqueta detectada y recortada automáticamente")
    except Exception as e:
        logger.warning(f"No se pudo detectar la etiqueta automáticamente: {e}")
    
    # PASO 2: Redimensionar si es muy pequeña (mejorar calidad)
    width, height = image.size
    target_size = 1200  # Tamaño objetivo más grande para mejor OCR
    
    if width < target_size or height < target_size:
        scale = max(target_size / width, target_size / height)
        new_size = (int(width * scale), int(height * scale))
        image = image.resize(new_size, Image.Resampling.LANCZOS)
        logger.info(f"Imagen redimensionada de {width}x{height} a {new_size[0]}x{new_size[1]}")
    
    # PASO 3: Convertir a escala de grises
    image = image.convert('L')
    
    # PASO 4: Aplicar CLAHE (Contrast Limited Adaptive Histogram Equalization)
    import cv2
    img_array = np.array(image)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    img_array = clahe.apply(img_array)
    image = Image.fromarray(img_array)
    
    # PASO 5: Aumentar el contraste más agresivamente
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(3.0)  # Aumentado de 2.5 a 3.0
    
    # PASO 6: Aumentar nitidez
    enhancer = ImageEnhance.Sharpness(image)
    image = enhancer.enhance(2.5)  # Aumentado de 2.0 a 2.5
    
    # PASO 7: Aplicar threshold adaptativo (mejor que threshold simple)
    img_array = np.array(image)
    
    # Usar Otsu's method para encontrar el threshold óptimo
    import cv2
    _, img_array = cv2.threshold(img_array, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    image = Image.fromarray(img_array)
    
    # PASO 8: Morfología para limpiar el texto
    kernel = np.ones((2, 2), np.uint8)
    img_array = np.array(image)
    img_array = cv2.morphologyEx(img_array, cv2.MORPH_CLOSE, kernel)
    image = Image.fromarray(img_array)
    
    # PASO 9: Reducir ruido final
    image = image.filter(ImageFilter.MedianFilter(size=3))
    
    return image

def extract_label_info(text: str) -> dict:
    """
    Extrae la información estructurada del texto OCR
    """
    logger.info(f"Texto extraído por OCR (primeros 200 chars): {text[:200]}")
    
    result = {
        "oc": None,
        "po": None,
        "estilo": None,
        "color": None,
        "talla": None,
        "tipo": None,
        "num_caja": None,
        "raw_text": text
    }
    
    # Limpiar texto - remover caracteres problemáticos pero mantener estructura
    text_clean = text.replace('\x00', '').replace('\r', '\n')
    
    # Limpiar el texto - mantener saltos de línea pero normalizar espacios
    lines = text_clean.split('\n')
    text_normalized = ' '.join(' '.join(line.split()) for line in lines if line.strip())
    
    # Si el texto está muy corrupto (más de 50% caracteres no-alfanuméricos), intentar otra estrategia
    alpha_ratio = sum(c.isalnum() or c.isspace() for c in text_normalized) / max(len(text_normalized), 1)
    if alpha_ratio < 0.5:
        logger.warning(f"Texto muy corrupto (alpha_ratio: {alpha_ratio:.2f}), limpiando agresivamente")
        # Mantener solo caracteres alfanuméricos, espacios y algunos especiales
        text_normalized = ''.join(c if c.isalnum() or c in ' /:.-' else ' ' for c in text_normalized)
        text_normalized = ' '.join(text_normalized.split())
    
    logger.info(f"Texto normalizado: {text_normalized[:200]}")
    
    # Extraer O/C - más flexible y tolerante a errores
    oc_patterns = [
        r'O[/\\]C[:\s]*(\d+)',
        r'O[/\\]?C\s*(\d+)',
        r'OC[:\s]*(\d+)',
        r'0[/\\]C[:\s]*(\d+)',  # 0 en lugar de O
        r'O[/\\]?C.*?(\d{6,7})',  # Buscar número de 6-7 dígitos después de O/C
    ]
    for pattern in oc_patterns:
        oc_match = re.search(pattern, text_normalized, re.IGNORECASE)
        if oc_match:
            result["oc"] = oc_match.group(1)
            logger.info(f"O/C encontrado: {result['oc']}")
            break
    
    # Extraer P.O - más flexible
    po_patterns = [
        r'P[.\s]*O[:\s]*([A-Z0-9]+)',
        r'P\.O[:\s]*([A-Z0-9]+)',
        r'PO[:\s]*([A-Z0-9]+)',
        r'P[.\s]*0[:\s]*([A-Z0-9]+)',  # 0 en lugar de O
        r'P\.O.*?([A-Z]\d{7})',  # Buscar patrón tipo C1008941
    ]
    for pattern in po_patterns:
        po_match = re.search(pattern, text_normalized, re.IGNORECASE)
        if po_match:
            result["po"] = po_match.group(1)
            logger.info(f"P.O encontrado: {result['po']}")
            break
    
    # Extraer ESTILO - mejorado para capturar P236 SP24 y variantes
    estilo_patterns = [
        r'ESTILO[:\s]*([A-Z0-9]+\s+[A-Z0-9]+)',  # P236 SP24
        r'ESTILO[:\s]*([A-Z0-9]{3,})',  # Al menos 3 caracteres
        r'(?:ESTILO|estilo)[:\s]*([A-Z0-9\s]+?)(?=COLOR|TALLA|$)',  # Hasta COLOR o TALLA
        r'P\d{3}\s*SP\d{2,3}',  # Patrón específico P236 SP24
        r'P\d{3}[A-Z0-9\s]{2,10}',  # P seguido de 3 dígitos y más caracteres
    ]
    for pattern in estilo_patterns:
        estilo_match = re.search(pattern, text_clean, re.IGNORECASE)
        if estilo_match:
            estilo_text = estilo_match.group(0) if 'P' in estilo_match.group(0) else estilo_match.group(1)
            result["estilo"] = estilo_text.replace('ESTILO:', '').replace('estilo:', '').strip()
            if ':' in result["estilo"]:
                result["estilo"] = result["estilo"].split(':')[1].strip()
            result["estilo"] = ' '.join(result["estilo"].split())  # Normalizar espacios
            logger.info(f"Estilo encontrado: {result['estilo']}")
            break
    
    # Si no encontró el estilo, buscar patrón P### SP## en todo el texto
    if not result["estilo"]:
        p_pattern = re.search(r'(P\d{3}\s*[A-Z]{0,3}\d{2,3})', text_clean, re.IGNORECASE)
        if p_pattern:
            result["estilo"] = p_pattern.group(1)
            result["estilo"] = ' '.join(result["estilo"].split())
            logger.info(f"Estilo encontrado (patrón P###): {result['estilo']}")
    
    # Extraer COLOR - mejorado
    color_patterns = [
        r'COLOR[:\s]*([A-Z\s]+?)(?=\s*TALLA|\s*CP|\s*$)',
        r'COLOR[:\s]*(CP\s+[A-Z\s]+?)(?=\s*TALLA|\s*$)',
        r'(?:COLOR|color)[:\s]*([A-Z\s]{3,}?)(?=\s*TALLA|\s*talla)',
        r'CP\s+[A-Z]{4,}',  # Patrón CP BOTTOMLAND
    ]
    for pattern in color_patterns:
        color_match = re.search(pattern, text_clean, re.IGNORECASE)
        if color_match:
            result["color"] = color_match.group(1).strip() if color_match.lastindex else color_match.group(0).strip()
            result["color"] = ' '.join(result["color"].split())
            logger.info(f"Color encontrado: {result['color']}")
            break
    
    # Extraer TALLA - más robusto
    talla_patterns = [
        r'TALLA[:\s]*([A-Z0-9]+)',
        r'(?:TALLA|talla)[:\s]*([XLMS2-9]+)',
        r'(?:TALLA|talla)[:\s]*([A-Z])\s',  # Una sola letra seguida de espacio
    ]
    for pattern in talla_patterns:
        talla_match = re.search(pattern, text_clean, re.IGNORECASE)
        if talla_match:
            result["talla"] = talla_match.group(1).strip()
            logger.info(f"Talla encontrada: {result['talla']}")
            break
    
    # Extraer tipo de prenda (CP TEE, etc)
    tipo_patterns = [
        r'(CP\s*TEE)',
        r'(CP\s*POLO)',
        r'(CP\s*HOODIE)',
        r'(CP\s*[A-Z]{3,})',
    ]
    for pattern in tipo_patterns:
        tipo_match = re.search(pattern, text_clean, re.IGNORECASE)
        if tipo_match:
            result["tipo"] = tipo_match.group(1).strip()
            result["tipo"] = ' '.join(result["tipo"].split())
            logger.info(f"Tipo encontrado: {result['tipo']}")
            break
    
    # Extraer número de caja (usualmente en una esquina, en un recuadro)
    num_caja_patterns = [
        r'\|\s*(\d{1,3})\s*\|',  # Entre barras |24|
        r'\[\s*(\d{1,3})\s*\]',  # Entre corchetes [24]
        r'(?:^|\n)(\d{1,3})(?:\n|$)',  # Solo en su propia línea
        r'\b(\d{2})\s*$',  # Número de 2 dígitos al final
    ]
    
    for pattern in num_caja_patterns:
        num_match = re.search(pattern, text_clean, re.MULTILINE)
        if num_match:
            result["num_caja"] = num_match.group(1)
            logger.info(f"Núm. caja encontrado: {result['num_caja']}")
            break
    
    # Si no encontró, tomar el último número de 1-3 dígitos que aparece
    if not result["num_caja"]:
        all_numbers = re.findall(r'\b(\d{1,3})\b', text_clean)
        if all_numbers:
            # Filtrar el O/C y P.O si los encontramos
            filtered_numbers = [n for n in all_numbers if n != result.get("oc") and n not in str(result.get("po", ""))]
            if filtered_numbers:
                result["num_caja"] = filtered_numbers[-1]
                logger.info(f"Núm. caja encontrado (último número): {result['num_caja']}")
    
    return result

@app.get("/")
async def root():
    """
    Endpoint raíz - información de la API
    """
    return {
        "message": "Label OCR API",
        "version": "1.0.0",
        "endpoints": {
            "health": "/health",
            "extract": "/api/extract-label"
        }
    }

@app.get("/health")
async def health_check():
    """
    Endpoint de health check
    """
    return {"status": "ok", "message": "API funcionando correctamente"}

@app.post("/api/extract-label")
async def extract_label(file: UploadFile = File(...), debug: bool = False):
    """
    Extrae información de una etiqueta de caja
    
    Args:
        file: Imagen de la etiqueta (JPG, PNG, etc)
        debug: Si es True, guarda imágenes intermedias para debugging
    
    Returns:
        JSON con los campos extraídos:
        - oc: Número de orden/cliente
        - po: Número de purchase order
        - estilo: Código de estilo del producto
        - color: Color del producto
        - talla: Talla del producto
        - tipo: Tipo de prenda (CP TEE, etc)
        - num_caja: Número de caja (usualmente en esquina)
        - raw_text: Texto completo extraído
    """
    try:
        # Validar que sea una imagen
        if not file.content_type.startswith('image/'):
            raise HTTPException(status_code=400, detail="El archivo debe ser una imagen")
        
        # Leer la imagen
        contents = await file.read()
        image = Image.open(io.BytesIO(contents))
        
        logger.info(f"Imagen recibida: {file.filename}, tamaño: {image.size}")
        
        # Guardar imagen original para debug
        if debug:
            import os
            os.makedirs("/tmp/debug", exist_ok=True)
            image.save("/tmp/debug/01_original.png")
        
        # Preprocesar la imagen
        processed_image = preprocess_image(image)
        
        # Guardar imagen procesada para debug
        if debug:
            processed_image.save("/tmp/debug/02_processed.png")
            logger.info("Imágenes de debug guardadas en /tmp/debug/")
        
        # Aplicar OCR con configuración optimizada para texto en etiquetas
        # Intentar con múltiples configuraciones PSM para mejor resultado
        configs = [
            r'--oem 3 --psm 6',   # Block of text
            r'--oem 3 --psm 11',  # Sparse text
            r'--oem 3 --psm 3',   # Fully automatic
            r'--oem 3 --psm 4',   # Single column
        ]
        
        best_text = ""
        best_config = ""
        
        for config in configs:
            try:
                text = pytesseract.image_to_string(processed_image, config=config, lang='eng')
                if len(text.strip()) > len(best_text.strip()):
                    best_text = text
                    best_config = config
            except Exception as e:
                logger.warning(f"Error con config {config}: {e}")
                continue
        
        text = best_text if best_text else pytesseract.image_to_string(processed_image, config=r'--oem 3 --psm 6', lang='eng')
        logger.info(f"Mejor configuración: {best_config}")
        logger.info(f"Texto extraído (primeros 200 chars): {text[:200]}")
        
        # Extraer información estructurada
        result = extract_label_info(text)
        
        logger.info(f"Resultado extraído: {result}")
        
        return {
            "success": True,
            "data": result,
            "debug_info": {
                "best_config": best_config,
                "image_size": f"{image.size[0]}x{image.size[1]}",
                "processed_size": f"{processed_image.size[0]}x{processed_image.size[1]}"
            } if debug else None
        }
        
    except Exception as e:
        logger.error(f"Error procesando imagen: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error procesando la imagen: {str(e)}")

@app.post("/api/extract-label-batch")
async def extract_label_batch(files: list[UploadFile] = File(...)):
    """
    Extrae información de múltiples etiquetas
    
    Args:
        files: Lista de imágenes de etiquetas
    
    Returns:
        Lista de JSON con los campos extraídos de cada imagen
    """
    results = []
    
    for file in files:
        try:
            contents = await file.read()
            image = Image.open(io.BytesIO(contents))
            processed_image = preprocess_image(image)
            
            custom_config = r'--oem 3 --psm 6'
            text = pytesseract.image_to_string(processed_image, config=custom_config, lang='eng')
            
            result = extract_label_info(text)
            results.append({
                "filename": file.filename,
                "success": True,
                "data": result
            })
        except Exception as e:
            logger.error(f"Error procesando {file.filename}: {str(e)}")
            results.append({
                "filename": file.filename,
                "success": False,
                "error": str(e)
            })
    
    return {
        "success": True,
        "total": len(files),
        "results": results
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)