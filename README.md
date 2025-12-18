# Label OCR API

API REST para extraer información de etiquetas de cajas usando OCR (Tesseract).

## 🚀 Características

- Extracción automática de campos de etiquetas:
  - O/C (Orden/Cliente)
  - P.O (Purchase Order)
  - ESTILO
  - COLOR
  - TALLA
  - TIPO (CP TEE, etc)
  - CANTIDAD
- Soporte para procesamiento individual y por lotes
- API REST lista para consumir desde cualquier aplicación (iOS, Android, Web)
- CORS habilitado para todos los orígenes

## 📋 Endpoints

### `GET /`
Información general de la API

### `GET /health`
Health check - verifica que la API esté funcionando

### `POST /api/extract-label`
Extrae información de una sola etiqueta

**Request:**
```bash
curl -X POST "http://localhost:8000/api/extract-label" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@etiqueta.jpg"
```

**Response:**
```json
{
  "success": true,
  "data": {
    "oc": "126750",
    "po": "C1008941",
    "estilo": "P236 SP24",
    "color": "CP BOTTOMLAND",
    "talla": "L",
    "tipo": "CP TEE",
    "cantidad": "24",
    "raw_text": "O/C 126750\nP.O: C1008941\n..."
  }
}
```

### `POST /api/extract-label-batch`
Extrae información de múltiples etiquetas

**Request:**
```bash
curl -X POST "http://localhost:8000/api/extract-label-batch" \
  -F "files=@etiqueta1.jpg" \
  -F "files=@etiqueta2.jpg"
```

## 🛠️ Instalación Local

### Requisitos
- Python 3.11+
- Tesseract OCR instalado en el sistema

#### Instalar Tesseract:

**macOS:**
```bash
brew install tesseract
```

**Ubuntu/Debian:**
```bash
sudo apt-get install tesseract-ocr tesseract-ocr-eng
```

**Windows:**
Descargar desde: https://github.com/UB-Mannheim/tesseract/wiki

### Instalar y ejecutar:

```bash
# Clonar o descargar el proyecto
cd label-ocr-api

# Crear entorno virtual
python -m venv venv
source venv/bin/activate  # En Windows: venv\Scripts\activate

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar
python main.py
```

La API estará disponible en: `http://localhost:8000`

Documentación interactiva: `http://localhost:8000/docs`

## 🐳 Deployment con Docker

### Construir y ejecutar localmente:

```bash
docker build -t label-ocr-api .
docker run -p 8000:8000 label-ocr-api
```

## ☁️ Deployment en Railway

Railway es la forma más fácil de deployar esta API.

### Paso 1: Crear cuenta en Railway
1. Ve a https://railway.app
2. Crea una cuenta (puedes usar GitHub)

### Paso 2: Deploy desde GitHub

1. Sube este código a un repositorio de GitHub
2. En Railway, click en "New Project"
3. Selecciona "Deploy from GitHub repo"
4. Selecciona tu repositorio
5. Railway detectará automáticamente el Dockerfile y lo deployará
6. Una vez deployado, Railway te dará una URL pública como:
   `https://tu-proyecto.railway.app`

### Paso 3: Configurar (opcional)

Railway automáticamente:
- Detecta el puerto 8000
- Asigna una URL pública
- Provee HTTPS automático
- Reinicia la app si hay errores

**Nota:** Railway tiene un plan gratuito con $5 de crédito mensual, suficiente para pruebas.

## ☁️ Deployment en Render

Alternativa gratuita similar a Railway.

### Pasos:

1. Ve a https://render.com y crea una cuenta
2. Click en "New +" → "Web Service"
3. Conecta tu repositorio de GitHub
4. Configuración:
   - **Name:** label-ocr-api
   - **Environment:** Docker
   - **Plan:** Free
5. Click en "Create Web Service"
6. Render te dará una URL como: `https://label-ocr-api.onrender.com`

**Nota:** El plan gratuito de Render puede tardar ~30 segundos en "despertar" si no ha recibido requests recientemente.

## 📱 Consumir desde Swift (iOS)

```swift
import Foundation

struct LabelData: Codable {
    let oc: String?
    let po: String?
    let estilo: String?
    let color: String?
    let talla: String?
    let tipo: String?
    let cantidad: String?
    let rawText: String?
    
    enum CodingKeys: String, CodingKey {
        case oc, po, estilo, color, talla, tipo, cantidad
        case rawText = "raw_text"
    }
}

struct APIResponse: Codable {
    let success: Bool
    let data: LabelData
}

func extractLabelInfo(from image: UIImage) async throws -> LabelData {
    // URL de tu API deployada
    let url = URL(string: "https://tu-api.railway.app/api/extract-label")!
    
    // Convertir imagen a JPEG
    guard let imageData = image.jpegData(compressionQuality: 0.8) else {
        throw NSError(domain: "ImageError", code: 1)
    }
    
    // Crear multipart form data
    var request = URLRequest(url: url)
    request.httpMethod = "POST"
    
    let boundary = UUID().uuidString
    request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
    
    var body = Data()
    body.append("--\(boundary)\r\n".data(using: .utf8)!)
    body.append("Content-Disposition: form-data; name=\"file\"; filename=\"label.jpg\"\r\n".data(using: .utf8)!)
    body.append("Content-Type: image/jpeg\r\n\r\n".data(using: .utf8)!)
    body.append(imageData)
    body.append("\r\n--\(boundary)--\r\n".data(using: .utf8)!)
    
    request.httpBody = body
    
    // Hacer request
    let (data, response) = try await URLSession.shared.data(for: request)
    
    guard let httpResponse = response as? HTTPURLResponse,
          httpResponse.statusCode == 200 else {
        throw NSError(domain: "NetworkError", code: 2)
    }
    
    // Decodificar respuesta
    let apiResponse = try JSONDecoder().decode(APIResponse.self, from: data)
    return apiResponse.data
}

// Uso:
// let labelData = try await extractLabelInfo(from: capturedImage)
// print("O/C: \(labelData.oc ?? "N/A")")
```

## 🧪 Probar la API

### Con cURL:

```bash
# Health check
curl http://localhost:8000/health

# Extraer etiqueta
curl -X POST "http://localhost:8000/api/extract-label" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@/path/to/imagen.jpg"
```

### Con Python:

```python
import requests

url = "http://localhost:8000/api/extract-label"

with open("etiqueta.jpg", "rb") as f:
    files = {"file": f}
    response = requests.post(url, files=files)
    print(response.json())
```

### Desde navegador:

Ve a `http://localhost:8000/docs` para usar la interfaz interactiva de Swagger.

## 🔧 Mejoras Futuras

- [ ] Autenticación con API keys
- [ ] Rate limiting
- [ ] Cache de resultados
- [ ] Entrenar modelo custom para mayor precisión
- [ ] Soporte para más tipos de etiquetas
- [ ] Webhook notifications
- [ ] Estadísticas de uso

## 📊 Logs y Monitoreo

Los logs se imprimen en stdout. En Railway/Render puedes verlos en tiempo real desde el dashboard.

## ❓ Troubleshooting

### El OCR no detecta bien el texto:
- Asegúrate que la foto tenga buena iluminación
- La etiqueta debe estar enfocada
- Evita ángulos muy inclinados
- Aumenta la resolución de la foto si es posible

### Error al deployar:
- Verifica que el Dockerfile esté en la raíz del proyecto
- Asegúrate que requirements.txt esté completo
- Revisa los logs del servicio

## 📄 Licencia

MIT

## 👤 Autor

Christian - Universidad del Valle de Guatemala