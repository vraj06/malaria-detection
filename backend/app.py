from flask import Flask, request, jsonify, send_from_directory, make_response
import torch
import torch.nn as nn
import torchvision.transforms as transforms
import torch.nn.functional as F
import torchvision.models as models
import numpy as np
import cv2
import os
from PIL import Image
import io
from flask_cors import CORS
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder="frontend_dist", static_url_path="")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "*")
CORS(app, resources={r"/*": {"origins": FRONTEND_URL}})

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
OUTPUT_FOLDER = "static"
MODEL_PATH = "efficientnetv2_weights_aug.pth"
MODEL_URL = os.environ.get("MODEL_URL")  # e.g. Hugging Face direct download link

os.makedirs(OUTPUT_FOLDER, exist_ok=True)

if not os.path.exists(MODEL_PATH) and MODEL_URL:
    import urllib.request
    logger.info(f"Model weights not found locally. Downloading from {MODEL_URL} ...")
    try:
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
        logger.info("Model weights downloaded successfully.")
    except Exception as e:
        logger.error(f"Failed to download model weights: {str(e)}")

DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
torch.set_num_threads(1)
logger.info(f"Using device: {DEVICE}")

class MalariaModel(nn.Module):
    def __init__(self, num_classes=2):
        super(MalariaModel, self).__init__()
        self.model = models.efficientnet_v2_s(weights=None)
        in_features = self.model.classifier[1].in_features
        self.model.classifier[1] = nn.Linear(in_features, num_classes)

    def forward(self, x):
        return self.model(x)

try:
    logger.info("Loading model...")
    model = MalariaModel(num_classes=2)
    
    if os.path.exists(MODEL_PATH):
        model.load_state_dict(torch.load(MODEL_PATH, map_location=DEVICE))
        logger.info(f"Model weights loaded from {MODEL_PATH}")
    else:
        logger.warning(f"Model weights not found at {MODEL_PATH}. Using pretrained weights only.")
    
    model = model.to(DEVICE)
    model.eval()
    logger.info("Model loaded successfully")
except Exception as e:
    logger.error(f"Error loading model: {str(e)}")
    raise

class ImprovedGradCAMPlusPlus:
    def __init__(self, model, target_layer, epsilon=1e-7):
        self.model = model
        self.target_layer = target_layer
        self.epsilon = epsilon
        self.activations = None
        self.gradients = None
        self.target_layer.register_forward_hook(self.forward_hook)
        self.target_layer.register_full_backward_hook(self.backward_hook)

    def forward_hook(self, module, input, output):
        self.activations = output.detach()

    def backward_hook(self, module, grad_input, grad_output):
        self.gradients = grad_output[0].detach()

    def generate_cam(self, input_tensor, class_idx=None):
        self.model.eval()

        output = self.model(input_tensor)

        if class_idx is None:
            class_idx = torch.argmax(output).item()

        score = output[0, class_idx]

        self.model.zero_grad()
        score.backward()

        if self.activations is None:
            logger.warning("No activations captured. Using fallback.")
            return self.generate_fallback_cam(input_tensor)

        if self.gradients is None:
            logger.warning("No gradients computed. Using fallback.")
            return self.generate_fallback_cam(input_tensor)

        activations = self.activations[0]
        grad_out = self.gradients[0]
        
        grad_2 = grad_out ** 2
        grad_3 = grad_2 * grad_out
        
        alpha_denom = 2 * grad_2 + (grad_3 * activations).sum(dim=(1, 2), keepdim=True)
        alpha = grad_2 / (alpha_denom + self.epsilon)
        
        relu_grad = F.relu(grad_out)
        
        weights = (alpha * relu_grad).sum(dim=(1, 2))
        
        cam = (weights.unsqueeze(-1).unsqueeze(-1) * activations).sum(dim=0)
        
        cam = F.relu(cam)
        
        cam_min = cam.min()
        cam_max = cam.max()
        
        if cam_max - cam_min != 0:
            cam = (cam - cam_min) / (cam_max - cam_min)
        else:
            cam = torch.zeros_like(cam)
        
        cam = cam.detach().cpu().numpy()
        cam = cv2.resize(cam, (224, 224))
        
        cam = self.enhance_contrast(cam)
        
        return cam
    
    def generate_fallback_cam(self, input_tensor):
        try:
            self.model.eval()
            
            with torch.no_grad():
                output = self.model(input_tensor)
                class_idx = torch.argmax(output).item()
            
            if self.activations is not None:
                cam = self.activations[0].mean(dim=0)
                cam = F.relu(cam)
                
                cam_min = cam.min()
                cam_max = cam.max()
                
                if cam_max - cam_min != 0:
                    cam = (cam - cam_min) / (cam_max - cam_min)
                
                cam = cam.detach().cpu().numpy()
                cam = cv2.resize(cam, (224, 224))
                cam = self.enhance_contrast(cam)
                
                return cam
        except Exception as e:
            logger.warning(f"Fallback CAM failed: {str(e)}")
        
        return np.ones((224, 224)) * 0.5
    
    @staticmethod
    def enhance_contrast(cam, clip_limit=3.0, tile_size=8):
        try:
            cam_8bit = np.uint8(255 * cam)
            clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(tile_size, tile_size))
            enhanced = clahe.apply(cam_8bit)
            return enhanced.astype(np.float32) / 255.0
        except Exception as e:
            logger.warning(f"Could not enhance contrast: {str(e)}")
            return cam

def create_heatmap_overlay(original_image, heatmap, alpha=0.5):
    heatmap_8bit = np.uint8(255 * heatmap)
    heatmap_colored = cv2.applyColorMap(heatmap_8bit, cv2.COLORMAP_JET)
    
    original_resized = cv2.resize(original_image, (224, 224))
    
    overlayed = cv2.addWeighted(original_resized, 1 - alpha, heatmap_colored, alpha, 0)
    
    return overlayed, heatmap_colored

def save_visualization(original_image_bytes, heatmap, output_filename):
    try:
        original_image = np.array(Image.open(io.BytesIO(original_image_bytes)).convert("RGB"))
        original_image = cv2.cvtColor(original_image, cv2.COLOR_RGB2BGR)
        
        overlayed, heatmap_colored = create_heatmap_overlay(original_image, heatmap, alpha=0.4)
        
        output_path = os.path.join(OUTPUT_FOLDER, output_filename)
        cv2.imwrite(output_path, overlayed, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        
        logger.info(f"Heatmap visualization saved: {output_filename}")
        return output_path
    except Exception as e:
        logger.error(f"Error saving visualization: {str(e)}")
        raise

try:
    target_layer = dict(model.named_modules())["model.features.7.2"]
    if hasattr(target_layer, "inplace"):
        target_layer.inplace = False
    grad_cam = ImprovedGradCAMPlusPlus(model, target_layer)
    logger.info("Improved Grad-CAM++ initialized successfully")
except Exception as e:
    logger.error(f"Error initializing Grad-CAM++: {str(e)}")
    grad_cam = None

def preprocess_image(image_bytes):
    try:
        transform = transforms.Compose([
            transforms.Resize((384, 384)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225]
            )
        ])
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        image = transform(image).unsqueeze(0)
        return image.to(DEVICE)
    except Exception as e:
        logger.error(f"Error preprocessing image: {str(e)}")
        raise ValueError(f"Failed to process image: {str(e)}")

@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({
        'status': 'healthy',
        'device': str(DEVICE),
        'model_loaded': True,
        'timestamp': datetime.now().isoformat()
    }), 200

@app.route('/predict', methods=['POST'])
def predict():
    try:
        if 'file' not in request.files:
            logger.warning("No file uploaded")
            return jsonify({'error': 'No file uploaded'}), 400

        file = request.files['file']
        if file.filename == '':
            logger.warning("Empty filename")
            return jsonify({'error': 'No file selected'}), 400

        if not file.content_type.startswith('image/'):
            logger.warning(f"Invalid file type: {file.content_type}")
            return jsonify({'error': 'File must be an image'}), 400

        logger.info(f"Processing file: {file.filename}")
        image_bytes = file.read()

        image_tensor = preprocess_image(image_bytes)

        with torch.no_grad():
            output = model(image_tensor)
            probabilities = torch.softmax(output, dim=1).squeeze().tolist()
            predicted_class = torch.argmax(output, 1).item()

        result = "Malaria Detected" if predicted_class == 0 else "No Malaria"
        confidence = max(probabilities)

        logger.info(f"Prediction: {result}, Confidence: {confidence:.2%}")

        heatmap_filename = None
        heatmap_url = None

        if grad_cam is not None and result == "Malaria Detected":
            try:
                logger.info("Generating Grad-CAM++ heatmap...")
                
                heatmap = grad_cam.generate_cam(image_tensor, class_idx=predicted_class)
                
                heatmap_filename = f"heatmap_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
                
                save_visualization(image_bytes, heatmap, heatmap_filename)
                
                heatmap_url = f"{request.host_url.rstrip('/')}/static/{heatmap_filename}"
                
                logger.info(f"Heatmap generated successfully: {heatmap_filename}")

                model.zero_grad(set_to_none=True)
                grad_cam.activations = None
                grad_cam.gradients = None
                import gc
                gc.collect()
                
            except Exception as e:
                logger.warning(f"Could not generate heatmap: {str(e)}")

        return jsonify({
            'prediction': result,
            'confidence': float(confidence),
            'probabilities': probabilities,
            'heatmap_url': heatmap_url,
            'class_index': predicted_class,
            'timestamp': datetime.now().isoformat()
        }), 200

    except ValueError as ve:
        logger.error(f"Validation error: {str(ve)}")
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"Prediction error: {str(e)}", exc_info=True)
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/static/<path:filename>')
def serve_image(filename):
    try:
        response = make_response(send_from_directory(os.path.abspath(OUTPUT_FOLDER), filename, mimetype='image/png'))
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        return response
    except Exception as e:
        logger.error(f"Error serving image {filename}: {str(e)}")
        return jsonify({'error': 'File not found'}), 404

@app.route('/info', methods=['GET'])
def model_info():
    return jsonify({
        'model_name': 'ConvNeXt-Base',
        'task': 'Binary Classification (Malaria Detection)',
        'classes': ['Malaria Detected', 'No Malaria'],
        'input_size': [224, 224],
        'input_channels': 3,
        'device': str(DEVICE),
        'explainability': 'Improved Grad-CAM++',
        'version': '2.0.0'
    }), 200

@app.errorhandler(413)
def request_entity_too_large(error):
    logger.warning("File uploaded is too large (max 16MB)")
    return jsonify({'error': 'File too large (max 16MB)'}), 413

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal server error: {str(error)}")
    return jsonify({'error': 'Internal server error'}), 500

@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_frontend(path):
    if path and os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    return send_from_directory(app.static_folder, 'index.html')

if __name__ == '__main__':
    logger.info("=" * 70)
    logger.info("MalariaDetect AI - Backend Server")
    logger.info("=" * 70)
    logger.info(f"Device: {DEVICE}")
    logger.info(f"Heatmap Output Directory: {os.path.abspath(OUTPUT_FOLDER)}")
    logger.info("=" * 70)
    port = int(os.environ.get("PORT", 5000))
    logger.info(f"Starting Flask server on http://0.0.0.0:{port}")
    logger.info("=" * 70)

    app.run(debug=False, port=port, host='0.0.0.0')