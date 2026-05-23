"""
Script to programmatically generate a clean, modern, native PowerPoint Presentation (.pptx)
of your Face Recognition Attendance System Architecture.

Prerequisites:
    pip install python-pptx

Usage:
    python generate_pptx.py
"""

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

def create_presentation():
    # 1. Initialize presentation
    prs = Presentation()
    prs.slide_width = Inches(13.33)  # 16:9 Widescreen standard width
    prs.slide_height = Inches(7.5)   # 16:9 Widescreen standard height

    # 2. Light Theme Design Tokens
    LIGHT_BG = RGBColor(255, 255, 255)     # Clean white background
    WHITE = RGBColor(255, 255, 255)        # Crisp white for dark containers/tables
    OFF_WHITE = RGBColor(248, 250, 252)    # Soft slate-50 background for containers
    TEXT_MAIN = RGBColor(15, 23, 42)       # Slate-900 (Deep Slate Navy) for high contrast text
    TEXT_MUTED = RGBColor(71, 85, 105)     # Slate-600 for subtitles and secondary details
    ACCENT_BLUE = RGBColor(29, 78, 216)    # Blue-700 for layout structural elements
    ACCENT_CYAN = RGBColor(14, 116, 144)   # Cyan-700 for distinct sub-headers and focuses
    ACCENT_RED = RGBColor(185, 28, 28)     # Red-700 for warnings/vulnerabilities
    ACCENT_GREEN = RGBColor(4, 120, 87)    # Emerald-700 for safeguards
    CARD_BORDER = RGBColor(226, 232, 240)  # Slate-200 for clean subtle outlines
    DARK_HEADER = RGBColor(30, 41, 59)     # Slate-800 for high-contrast table/code headers

    # Helper to apply background color to slides
    def set_slide_background(slide, color):
        background = slide.background
        fill = background.fill
        fill.solid()
        fill.fore_color.rgb = color

    # Helper to add standardized clean title and subtitle headers
    def add_slide_header(slide, title_text, subtitle_text):
        title_box = slide.shapes.add_textbox(Inches(0.75), Inches(0.5), Inches(11.83), Inches(1.2))
        tf = title_box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0
        
        # Slide Title
        p_title = tf.paragraphs[0]
        p_title.text = title_text
        p_title.font.name = 'Arial'
        p_title.font.size = Pt(32)
        p_title.font.bold = True
        p_title.font.color.rgb = TEXT_MAIN
        
        # Slide Subtitle
        p_sub = tf.add_paragraph()
        p_sub.text = subtitle_text.upper()
        p_sub.font.name = 'Arial'
        p_sub.font.size = Pt(10)
        p_sub.font.bold = True
        p_sub.font.color.rgb = ACCENT_CYAN
        p_sub.space_before = Pt(4)

    # ==========================================================
    # SLIDE 1: COVER SLIDE
    # ==========================================================
    blank_layout = prs.slide_layouts[6] # Blank slide template
    slide_1 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_1, LIGHT_BG)

    title_box = slide_1.shapes.add_textbox(Inches(0.75), Inches(1.8), Inches(11.83), Inches(4.0))
    tf = title_box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    # Main Title
    p_main = tf.paragraphs[0]
    p_main.text = "Next-Gen Face Recognition\n& Attendance System"
    p_main.font.name = 'Arial'
    p_main.font.size = Pt(44)
    p_main.font.bold = True
    p_main.font.color.rgb = TEXT_MAIN
    p_main.space_after = Pt(14)

    # Subtitle Description
    p_desc = tf.add_paragraph()
    p_desc.text = "An enterprise-grade biometric security architecture featuring real-time liveness assessment, deep texture matching, and scalable vector search."
    p_desc.font.name = 'Arial'
    p_desc.font.size = Pt(16)
    p_desc.font.color.rgb = TEXT_MUTED
    p_desc.space_after = Pt(36)

    # Metadata Stack
    p_meta = tf.add_paragraph()
    p_meta.text = "Backend Subsystem: FastAPI Async Engine    |    Frontend Engine: React Web Camera    |    Datastore Subsystem: PostgreSQL + pgvector"
    p_meta.font.name = 'Arial'
    p_meta.font.size = Pt(11)
    p_meta.font.color.rgb = ACCENT_BLUE
    p_meta.font.bold = True

    # ==========================================================
    # SLIDE 2: ARCHITECTURE STACK
    # ==========================================================
    slide_2 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_2, LIGHT_BG)
    add_slide_header(slide_2, "Unified Architecture Design", "Underlying system components & interaction pipeline")

    # Column 1 Card (React Frontend Subsystem)
    col1_box = slide_2.shapes.add_textbox(Inches(0.75), Inches(2.0), Inches(5.6), Inches(4.5))
    tf1 = col1_box.text_frame
    tf1.word_wrap = True
    tf1.margin_left = tf1.margin_right = tf1.margin_top = tf1.margin_bottom = Inches(0.2)
    
    p_col1_header = tf1.paragraphs[0]
    p_col1_header.text = "Client Browser Layer (React)"
    p_col1_header.font.name = 'Arial'
    p_col1_header.font.size = Pt(18)
    p_col1_header.font.bold = True
    p_col1_header.font.color.rgb = ACCENT_BLUE
    p_col1_header.space_after = Pt(14)

    bullets1 = [
        "MediaStream API Integration: Controls user hardware cameras directly to configure target resolutions (ideal: 1920x1080 / 1280x720).",
        "Image Frame Capturer: Extracts raw pixel buffers from video frames, transforming canvases into clean, high-density JPEG binary representations.",
        "Asynchronous Interceptors: Handles real-time API state exchanges, triggering local interface events during matching or spoof attempts."
    ]
    for b in bullets1:
        p = tf1.add_paragraph()
        p.text = "• " + b
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # Column 2 Card (FastAPI / Database Subsystem)
    col2_box = slide_2.shapes.add_textbox(Inches(6.98), Inches(2.0), Inches(5.6), Inches(4.5))
    tf2 = col2_box.text_frame
    tf2.word_wrap = True
    tf2.margin_left = tf2.margin_right = tf2.margin_top = tf2.margin_bottom = Inches(0.2)
    
    p_col2_header = tf2.paragraphs[0]
    p_col2_header.text = "Biometric Pipeline & Database Subsystem"
    p_col2_header.font.name = 'Arial'
    p_col2_header.font.size = Pt(18)
    p_col2_header.font.bold = True
    p_col2_header.font.color.rgb = ACCENT_BLUE
    p_col2_header.space_after = Pt(14)

    bullets2 = [
        "FastAPI Core Services: Operates completely asynchronously to pipeline network inputs, image processing, database queries, and log writes.",
        "InsightFace ONNX Engine: Embeds runtime models for precise landmark regression, facial extraction, and normal cropped alignment.",
        "PostgreSQL Identity Vault: Relational model integration leveraging pgvector indexing to process millions of similarity matches."
    ]
    for b in bullets2:
        p = tf2.add_paragraph()
        p.text = "• " + b
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # ==========================================================
    # SLIDE 3: ENROLLMENT FLOW
    # ==========================================================
    slide_3 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_3, LIGHT_BG)
    add_slide_header(slide_3, "Multi-Angle Enrollment Process", "Step-by-step pipeline for employee profile creation")

    # Flow Explanation Box
    flow_text_box = slide_3.shapes.add_textbox(Inches(0.75), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_flow_text = flow_text_box.text_frame
    tf_flow_text.word_wrap = True
    
    p_ft_header = tf_flow_text.paragraphs[0]
    p_ft_header.text = "How the Enrollment Routine Operates:"
    p_ft_header.font.name = 'Arial'
    p_ft_header.font.size = Pt(18)
    p_ft_header.font.bold = True
    p_ft_header.font.color.rgb = ACCENT_CYAN
    p_ft_header.space_after = Pt(14)

    steps_desc = [
        "Multi-Frame Submission: Client transmits 5 distinct physical head poses over standard multipart HTTP form payloads.",
        "Crop & Alignment Normalization: Extracted face coordinates are mapped utilizing landmark tracking algorithms to yield normal, structured 112x112 pixel arrays.",
        "Liveness Validation Engine: Frames are verified for liveness before any database updates occur to prevent registering static photos.",
        "Biometric Centroid Math: Evaluates vector embeddings across all valid captured frames, calculating a unified normalized centroid coordinate."
    ]
    for step in steps_desc:
        p = tf_flow_text.add_paragraph()
        p.text = "• " + step
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # Step-by-Step Block Display Box
    steps_box = slide_3.shapes.add_textbox(Inches(6.98), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_steps = steps_box.text_frame
    tf_steps.word_wrap = True
    
    diagram_steps = [
        "1. Admin uploads metadata & webcam stream captures",
        "2. InsightFace registers 2D/3D facial landmarks",
        "3. Anti-Spoof validation scan execution (MiniFASNet)",
        "4. SFace compiles biometric identity coordinate array",
        "5. Final Centroid vector saved as Postgres pgvector row"
    ]
    for idx, d_step in enumerate(diagram_steps):
        p = tf_steps.add_paragraph() if idx > 0 else tf_steps.paragraphs[0]
        p.text = d_step
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.bold = True
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(16)
        if idx < len(diagram_steps) - 1:
            p_arrow = tf_steps.add_paragraph()
            p_arrow.text = "    ▼"
            p_arrow.font.name = 'Arial'
            p_arrow.font.size = Pt(11)
            p_arrow.font.color.rgb = ACCENT_CYAN
            p_arrow.space_after = Pt(16)

    # ==========================================================
    # SLIDE 4: VERIFICATION FLOW
    # ==========================================================
    slide_4 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_4, LIGHT_BG)
    add_slide_header(slide_4, "Real-Time Verification & Logging", "Sub-second identification pipeline for daily check-ins")

    # Column 1: Verification Logic
    v_text_box = slide_4.shapes.add_textbox(Inches(0.75), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_v_text = v_text_box.text_frame
    tf_v_text.word_wrap = True
    
    p_vt_header = tf_v_text.paragraphs[0]
    p_vt_header.text = "Operational Processing Steps:"
    p_vt_header.font.name = 'Arial'
    p_vt_header.font.size = Pt(18)
    p_vt_header.font.bold = True
    p_vt_header.font.color.rgb = ACCENT_CYAN
    p_vt_header.space_after = Pt(14)

    v_steps_desc = [
        "Continuous Scanning Loop: Front-end terminal continuously samples camera frames and sends them to the backend API endpoint.",
        "Hardware-Accelerated Liveness Gate: Evaluates texture depth parameters, rejecting spoofs instantly with no identity validation overhead.",
        "Relational DB Vector Comparison: Executes matching query within Postgres using L2 cosine similarity matching operators.",
        "Threshold Configuration: Access is granted if the vector distance matches settings (distance <= MATCH_THRESHOLD).",
        "Asynchronous Logger: Appends verified checks directly to database logs without blocking subsequent recognition loops."
    ]
    for step in v_steps_desc:
        p = tf_v_text.add_paragraph()
        p.text = "• " + step
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # Column 2: Diagram Stages
    v_steps_box = slide_4.shapes.add_textbox(Inches(6.98), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_v_steps = v_steps_box.text_frame
    tf_v_steps.word_wrap = True
    
    v_diagram_steps = [
        "1. Client posts live camera frame to /api/verify",
        "2. Intercepts and rejects if liveness is below threshold",
        "3. SFace model computes 512-dimension vector array",
        "4. Cosine similarity search against DB identities",
        "5. Log attendance event and return HTTP 200 SUCCESS"
    ]
    for idx, d_step in enumerate(v_diagram_steps):
        p = tf_v_steps.add_paragraph() if idx > 0 else tf_v_steps.paragraphs[0]
        p.text = d_step
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.bold = True
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(16)
        if idx < len(v_diagram_steps) - 1:
            p_arrow = tf_v_steps.add_paragraph()
            p_arrow.text = "    ▼"
            p_arrow.font.name = 'Arial'
            p_arrow.font.size = Pt(11)
            p_arrow.font.color.rgb = ACCENT_CYAN
            p_arrow.space_after = Pt(16)

    # ==========================================================
    # SLIDE 5: MODEL MATRIX TABLE
    # ==========================================================
    slide_5 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_5, LIGHT_BG)
    add_slide_header(slide_5, "Biometric Model Comparison Matrix", "A factual comparison of our core models against alternative options")

    # Slide 5 contains a neat data presentation grid
    rows = 5
    cols = 4
    left = Inches(0.75)
    top = Inches(2.0)
    width = Inches(11.83)
    height = Inches(4.2)

    table_shape = slide_5.shapes.add_table(rows, cols, left, top, width, height)
    table = table_shape.table

    # Set column widths
    table.columns[0].width = Inches(2.0)
    table.columns[1].width = Inches(2.5)
    table.columns[2].width = Inches(2.5)
    table.columns[3].width = Inches(4.83)

    # Header Data (Modern Navy Header with White text for contrast on light background)
    headers = ["MODEL CLASS", "MODEL NAME", "INPUT SPECS", "KEY CHARACTERISTICS"]
    for i, name in enumerate(headers):
        cell = table.cell(0, i)
        cell.text = name
        cell.fill.solid()
        cell.fill.fore_color.rgb = DARK_HEADER
        p = cell.text_frame.paragraphs[0]
        p.font.name = 'Arial'
        p.font.size = Pt(12)
        p.font.bold = True
        p.font.color.rgb = WHITE

    # Table Data Row Stack
    table_data = [
        ["Liveness (PAD)", "minifasnet.onnx", "80x80 pixels, RGB", "Superb speed (~10ms). Evaluates face depth vectors and structural skin curvature. Defends against paper/display copies."],
        ["Liveness (PAD)", "deep_pix_bis.onnx", "224x224 pixels, RGB", "Runs pixel-level texture maps. Captures subtle micro-texture differences but has a higher CPU/GPU footprint."],
        ["Recognition", "sface.onnx", "112x112 pixels, BGR", "Creates dense 512-dimension spatial vectors. Highly accurate and resistant to variations in ambient lighting."],
        ["Recognition", "mobilefacenet", "112x112 pixels, RGB", "Optimized lightweight feature extractor. Fits edge hardware easily, but accuracy drops under low-light conditions."]
    ]

    for row_idx, row_values in enumerate(table_data):
        for col_idx, text_val in enumerate(row_values):
            cell = table.cell(row_idx + 1, col_idx)
            cell.text = text_val
            # Soft gray background for row cells
            cell.fill.solid()
            cell.fill.fore_color.rgb = OFF_WHITE
            p = cell.text_frame.paragraphs[0]
            p.font.name = 'Arial'
            p.font.size = Pt(11)
            p.font.color.rgb = TEXT_MAIN
            p.space_after = Pt(2)

    # ==========================================================
    # SLIDE 6: LIVENESS ATTACK MITIGATION
    # ==========================================================
    slide_6 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_6, LIGHT_BG)
    add_slide_header(slide_6, "Liveness Engineering & Attack Mitigation", "Physical defense layers built directly into our pipeline")

    # Column 1 Card (Threat Profile)
    threat_box = slide_6.shapes.add_textbox(Inches(0.75), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_threat = threat_box.text_frame
    tf_threat.word_wrap = True
    tf_threat.margin_left = tf_threat.margin_right = tf_threat.margin_top = tf_threat.margin_bottom = Inches(0.2)
    
    p_col_threat = tf_threat.paragraphs[0]
    p_col_threat.text = "Primary Attack Vulnerabilities"
    p_col_threat.font.name = 'Arial'
    p_col_threat.font.size = Pt(18)
    p_col_threat.font.bold = True
    p_col_threat.font.color.rgb = ACCENT_RED   # Threat warnings highlighted in Red
    p_col_threat.space_after = Pt(14)

    threat_points = [
        "Digital Display Spoof: High-resolution modern screens or realistic printed portrait masks present valid facial dimensions that fool typical image classifiers.",
        "Camera Zoom / Blur Exploits: Holding a fake display device far from the camera naturally blurs screen border details. The network gets fooled because the cropped bounding box matches typical human dimensions."
    ]
    for tp in threat_points:
        p = tf_threat.add_paragraph()
        p.text = "• " + tp
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # Column 2 Card (Solutions Profile)
    solution_box = slide_6.shapes.add_textbox(Inches(6.98), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_sol = solution_box.text_frame
    tf_sol.word_wrap = True
    tf_sol.margin_left = tf_sol.margin_right = tf_sol.margin_top = tf_sol.margin_bottom = Inches(0.2)
    
    p_col_sol = tf_sol.paragraphs[0]
    p_col_sol.text = "Software Safeguards Implemented"
    p_col_sol.font.name = 'Arial'
    p_col_sol.font.size = Pt(18)
    p_col_sol.font.bold = True
    p_col_sol.font.color.rgb = ACCENT_GREEN   # Secure safeguards highlighted in Emerald Green
    p_col_sol.space_after = Pt(14)

    sol_points = [
        "Scale Factor Expansion (4.0): Enlarges the bounding box crop context to scan external areas, immediately exposing hands, clothing, device edges, or background screens.",
        "The Distance Gate (>=170px): Rejects facial captures with cropped bounding boxes below 170px width. This forces spoof attempts close to the lens where pixel moiré patterns stand out.",
        "Correct Logit Class Mapping: Configured directly to verify Index 2 targets, ensuring correct genuine class extraction and removing false validation failures."
    ]
    for sp in sol_points:
        p = tf_sol.add_paragraph()
        p.text = "• " + sp
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # ==========================================================
    # SLIDE 7: DATABASE & SCALABILITY DESIGN
    # ==========================================================
    slide_7 = prs.slides.add_slide(blank_layout)
    set_slide_background(slide_7, LIGHT_BG)
    add_slide_header(slide_7, "Database Design & High-Velocity Scalability", "Enabling lightning-fast similarity matches as the directory grows")

    # Column 1 Code Box (Retains dark IDE look so SQL syntax stands out on light slides)
    code_box = slide_7.shapes.add_textbox(Inches(0.75), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_code = code_box.text_frame
    tf_code.word_wrap = True
    tf_code.margin_left = tf_code.margin_right = tf_code.margin_top = tf_code.margin_bottom = Inches(0.2)
    
    p_col_code = tf_code.paragraphs[0]
    p_col_code.text = "Biometric Storage Schema"
    p_col_code.font.name = 'Arial'
    p_col_code.font.size = Pt(18)
    p_col_code.font.bold = True
    p_col_code.font.color.rgb = ACCENT_BLUE
    p_col_code.space_after = Pt(14)

    p_code_pre = tf_code.add_paragraph()
    p_code_pre.text = "PostgreSQL Table Layout Example:\n"
    p_code_pre.font.name = 'Arial'
    p_code_pre.font.size = Pt(12)
    p_code_pre.font.color.rgb = TEXT_MUTED

    p_code_body = tf_code.add_paragraph()
    p_code_body.text = "CREATE TABLE employees (\n    employee_id VARCHAR(50) PRIMARY KEY,\n    name VARCHAR(100) NOT NULL,\n    embedding vector(512), -- Identity Coordinate\n    created_at TIMESTAMP DEFAULT NOW()\n);"
    p_code_body.font.name = 'Courier New'
    p_code_body.font.size = Pt(12)
    p_code_body.font.color.rgb = ACCENT_CYAN

    # Column 2 Text Box
    scale_box = slide_7.shapes.add_textbox(Inches(6.98), Inches(2.0), Inches(5.6), Inches(4.5))
    tf_scale = scale_box.text_frame
    tf_scale.word_wrap = True
    tf_scale.margin_left = tf_scale.margin_right = tf_scale.margin_top = tf_scale.margin_bottom = Inches(0.2)
    
    p_col_scale = tf_scale.paragraphs[0]
    p_col_scale.text = "Built-in Optimization for Growth"
    p_col_scale.font.name = 'Arial'
    p_col_scale.font.size = Pt(18)
    p_col_scale.font.bold = True
    p_col_scale.font.color.rgb = ACCENT_BLUE
    p_col_scale.space_after = Pt(14)

    scale_points = [
        "Native Cosine Operators: Runs native, hardware-accelerated cosine distance comparisons (using pgvector <=> operator) directly inside SQL queries.",
        "Single database layer: Eliminates the complexity and network overhead of managing separate isolated vector database clusters.",
        "HNSW Graph Indexing: For directories larger than 10,000 users, we apply Hierarchical Navigable Small World indexes, maintaining O(log N) search times."
    ]
    for s_pt in scale_points:
        p = tf_scale.add_paragraph()
        p.text = "• " + s_pt
        p.font.name = 'Arial'
        p.font.size = Pt(13)
        p.font.color.rgb = TEXT_MAIN
        p.space_after = Pt(10)

    # Save the output presentation file
    prs.save("face_recognition_walkthrough.pptx")
    print("SUCCESS: 'face_recognition_walkthrough.pptx' generated successfully inside your workspace directory!")

if __name__ == "__main__":
    create_presentation()