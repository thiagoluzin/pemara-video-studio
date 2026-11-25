import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var timeline
    readonly property var ctl: timeline.warp
    property bool expanded: false
    property int selectedPoint: 4
    Layout.fillWidth: true
    function sync() {
        var p = ctl.points[selectedPoint];
        if (p) { px.text = String(p.x); py.text = String(p.y); }
        drawing.requestPaint();
    }
    Connections { target: panel.ctl; function onChanged() { panel.sync(); } }
    PvsButton { objectName: "warpToggle"; text: panel.expanded ? "▾ Warp · malha3×3" : "▸ Warp · malha3×3"; onClicked: panel.expanded = !panel.expanded }
    ColumnLayout {
        visible: panel.expanded
        Layout.fillWidth: true
        Label { text: "Deformação linear por triângulos: arraste um dos nove nós ou ajuste X/Y. Aplique e compare no Programa. Bordas externas ficam transparentes; linhas cruzadas ou triângulos dobrados são recusados. Warp vem antes da transformação do clipe."; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted }
        RowLayout {
            PvsButton { objectName: "warpBegin"; text: "Editar malha"; onClicked: panel.ctl.begin() }
            PvsButton { objectName: "warpReset"; text: "Redefinir"; enabled: panel.ctl.ready; onClicked: panel.ctl.reset() }
            CheckBox { objectName: "warpEnabled"; text: "Ativa"; checked: panel.ctl.enabled; enabled: panel.ctl.ready; onClicked: panel.ctl.setEnabled(checked) }
        }
        Canvas {
            id: drawing
            objectName: "warpMesh"
            Layout.fillWidth: true
            Layout.preferredHeight: 180
            function sx(x) { return (x + 0.5) * width / 2; }
            function sy(y) { return (y + 0.5) * height / 2; }
            onPaint: {
                var ctx = getContext("2d"); ctx.clearRect(0, 0, width, height);
                ctx.fillStyle = "#252932"; ctx.fillRect(0, 0, width, height);
                ctx.strokeStyle = "#737b89"; ctx.strokeRect(sx(0), sy(0), width/2, height/2);
                var ps = panel.ctl.points;
                if (ps.length !== 9) return;
                ctx.strokeStyle = "#6ca7f8"; ctx.lineWidth = 1.5;
                for (var i=0; i<9; ++i) {
                    for (var j=0; j<2; ++j) {
                        var target = j === 0 ? (i%3 < 2 ? i+1 : -1) : (i < 6 ? i+3 : -1);
                        if (target < 0) continue;
                        ctx.beginPath(); ctx.moveTo(sx(ps[i].x), sy(ps[i].y)); ctx.lineTo(sx(ps[target].x), sy(ps[target].y)); ctx.stroke();
                    }
                    if (i<6 && i%3<2) { ctx.beginPath(); ctx.moveTo(sx(ps[i].x), sy(ps[i].y)); ctx.lineTo(sx(ps[i+4].x), sy(ps[i+4].y)); ctx.stroke(); }
                    ctx.fillStyle = i === panel.selectedPoint ? "#ffcc66" : "#d3e4ff";
                    ctx.beginPath(); ctx.arc(sx(ps[i].x), sy(ps[i].y), 5, 0, 2*Math.PI); ctx.fill();
                }
            }
            MouseArea {
                anchors.fill: parent
                enabled: panel.ctl.ready
                property int node: -1
                onPressed: function(mouse) {
                    var ps=panel.ctl.points; var best=144; node=-1;
                    for (var i=0; i<ps.length; ++i) { var d=Math.pow(mouse.x-drawing.sx(ps[i].x),2)+Math.pow(mouse.y-drawing.sy(ps[i].y),2); if (d<best) { best=d; node=i; } }
                    if (node>=0) { panel.selectedPoint=node; point.currentIndex=node; panel.sync(); }
                }
                onPositionChanged: function(mouse) {
                    if (!pressed || node<0) return;
                    panel.ctl.setPoint(node, Math.max(-0.5, Math.min(1.5, 2*mouse.x/width-0.5)), Math.max(-0.5, Math.min(1.5, 2*mouse.y/height-0.5)));
                }
                onReleased: node=-1
                onCanceled: node=-1
            }
        }
        RowLayout {
            ComboBox { id: point; objectName: "warpPoint"; model: ["1 · canto superior esquerdo", "2 · topo", "3 · canto superior direito", "4 · esquerda", "5 · centro", "6 · direita", "7 · canto inferior esquerdo", "8 · base", "9 · canto inferior direito"]; currentIndex: 4; Layout.fillWidth: true; onActivated: { panel.selectedPoint=currentIndex; panel.sync(); } }
            TextField { id: px; objectName: "warpPointX"; text: "0.5"; Layout.preferredWidth: 60 }
            TextField { id: py; objectName: "warpPointY"; text: "0.5"; Layout.preferredWidth: 60 }
            PvsButton { objectName: "warpSetPoint"; text: "Ajustar"; enabled: panel.ctl.ready; onClicked: panel.ctl.setPoint(panel.selectedPoint, Number(px.text.replace(",", ".")), Number(py.text.replace(",", "."))) }
        }
        Label { text: panel.ctl.message; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted }
        RowLayout {
            PvsButton { objectName: "warpApply"; text: "Aplicar"; enabled: panel.ctl.ready; onClicked: panel.ctl.apply() }
            PvsButton { objectName: "warpRemove"; text: "Remover"; onClicked: panel.ctl.remove() }
        }
    }
}
