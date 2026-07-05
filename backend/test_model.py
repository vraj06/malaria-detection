import torch
import torchvision.transforms as transforms
from PIL import Image
import io
import torch
import torch.nn as nn
from torchvision.models import convnext_base

# Define the model (Use the exact architecture used during training)
class MalariaModel(nn.Module):
    def __init__(self):
        super(MalariaModel, self).__init__()
        self.model = convnext_base(weights="DEFAULT")  # Load ConvNeXt Base with pretrained weights
        in_features = self.model.classifier[2].in_features  # Get input size of the classifier layer
        self.model.classifier[2] = nn.Linear(in_features, 2)  # Adjust output classes to 2

    def forward(self, x):
        return self.model(x)

# Create model instance
model = MalariaModel()

# Load weights
model.load_state_dict(torch.load("backend\Convnext_weights.pth", map_location=torch.device('cpu')))

# Set to evaluation mode
model.eval()

print("✅ Model loaded successfully and set to evaluation mode!")

# Image preprocessing function
def preprocess_image(image_bytes):
    transform = transforms.Compose([
        transforms.Resize((224, 224)),  # Resize image to match model input
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])  # Standard ImageNet normalization
    ])
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")  # Open image from bytes
    image = transform(image).unsqueeze(0)  # Add batch dimension
    return image

# Function to predict malaria from an uploaded image
def predict(image_bytes):
    image = preprocess_image(image_bytes)
    with torch.no_grad():
        output = model(image)
        probabilities = torch.softmax(output, dim=1).squeeze().tolist()  # Get probabilities for each class
        predicted_class = torch.argmax(output, 1).item()  # Get class with highest probability
    result = "Malaria Detected" if predicted_class == 1 else "No Malaria"
    return result, probabilities  # Return prediction and probabilities

# Example usage (for manual testing)
with open("C:/Users/SHIVAM/Downloads/image.jpeg", "rb") as f:  # Replace with actual image file
    image_bytes = f.read()

result, probabilities = predict(image_bytes)
print(f"Prediction: {result}")
print(f"Probabilities: {probabilities}")
