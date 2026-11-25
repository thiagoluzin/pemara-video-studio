import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: editor
    property var points: [[0,0],[1,1]]
    property var draft: null
    property int selectedIndex: 0
    readonly property var shown: draft || points
    signal began()
    signal committed(var points)
    signal ended()
    spacing: 4
    function copyPoints() { return editor.points.map(function(p) { return [Number(p[0]),Number(p[1])]; }); }
    function submitPoint(x,y) {
        var out=copyPoints(); if (selectedIndex<0 || selectedIndex>=out.length) return;
        out[selectedIndex]=[Number(x),Number(y)]; began(); committed(out); ended();
    }
    function removePoint() {
        if (selectedIndex<=0 || selectedIndex>=points.length-1) return;
        var out=copyPoints(); out.splice(selectedIndex,1); began(); committed(out); ended();
        selectedIndex=Math.min(selectedIndex,out.length-1);
    }
    onPointsChanged: { if (!pointer.pressed) draft=null; selectedIndex=Math.min(selectedIndex,points.length-1); plot.requestPaint(); }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 170
        color: Theme.stage
        border.color: Theme.line
        Canvas {
            id: plot
            objectName: "gradeCurveCanvas"
            anchors.fill: parent
            anchors.margins: 8
            function interpolate(p,x) {
                // Natural cubic spline, matching the curve's control-point model.
                var n=p.length, y2=[], u=[], i;
                if (n<2) return x;
                if (x<=p[0][0]) return p[0][1];
                if (x>=p[n-1][0]) return p[n-1][1];
                y2[0]=0;u[0]=0;
                for (i=1;i<n-1;i++) {
                    var sig=(p[i][0]-p[i-1][0])/(p[i+1][0]-p[i-1][0]);
                    var den=sig*y2[i-1]+2;
                    y2[i]=(sig-1)/den;
                    var slopes=(p[i+1][1]-p[i][1])/(p[i+1][0]-p[i][0])-(p[i][1]-p[i-1][1])/(p[i][0]-p[i-1][0]);
                    u[i]=(6*slopes/(p[i+1][0]-p[i-1][0])-sig*u[i-1])/den;
                }
                y2[n-1]=0;
                for (i=n-2;i>=0;i--) y2[i]=y2[i]*y2[i+1]+u[i];
                var k=0;while(k<n-2 && x>p[k+1][0]) k++;
                var h=p[k+1][0]-p[k][0];if(h<=0) return x;
                var a=(p[k+1][0]-x)/h,b=(x-p[k][0])/h;
                return Math.max(0,Math.min(1,a*p[k][1]+b*p[k+1][1]+((a*a*a-a)*y2[k]+(b*b*b-b)*y2[k+1])*h*h/6));
            }
            onPaint: {
                var c=getContext("2d");c.clearRect(0,0,width,height);c.lineWidth=1;c.strokeStyle=Theme.line;
                for(var k=0;k<=4;k++){c.beginPath();c.moveTo(width*k/4,0);c.lineTo(width*k/4,height);c.moveTo(0,height*k/4);c.lineTo(width,height*k/4);c.stroke();}
                var p=editor.shown;c.strokeStyle="#f0c96c";c.lineWidth=2;c.beginPath();
                for(var x=0;x<=128;x++){var xx=x/128,yy=interpolate(p,xx);if(x===0)c.moveTo(xx*width,(1-yy)*height);else c.lineTo(xx*width,(1-yy)*height);}c.stroke();
                for(var i=0;i<p.length;i++){c.beginPath();c.arc(p[i][0]*width,(1-p[i][1])*height,4,0,Math.PI*2);c.fillStyle=i===editor.selectedIndex?"#ffffff":"#f0c96c";c.fill();}
            }
            MouseArea {
                id: pointer
                objectName: "gradeCurvePointer"
                anchors.fill: parent
                function nearest(mouse) {
                    var nearest=-1,best=144;
                    for(var i=0;i<editor.shown.length;i++){var dx=mouse.x-editor.shown[i][0]*width,dy=mouse.y-(1-editor.shown[i][1])*height,d=dx*dx+dy*dy;if(d<best){best=d;nearest=i;}}
                    return nearest;
                }
                onPressed: function(mouse) {
                    editor.draft=editor.copyPoints();var index=nearest(mouse);
                    if(index<0){for(var j=0;j<editor.draft.length;j++){if(Math.abs(editor.draft[j][0]-mouse.x/width)<.001){index=j;break;}}}
                    if(index<0 && editor.draft.length<32){var x=Math.max(0.001,Math.min(.999,mouse.x/width));editor.draft.push([x,Math.max(0,Math.min(1,1-mouse.y/height))]);editor.draft.sort(function(a,b){return a[0]-b[0];});index=editor.draft.findIndex(function(p){return p[0]===x;});}
                    editor.selectedIndex=Math.max(0,index);editor.began();plot.requestPaint();
                }
                onPositionChanged: function(mouse) {
                    if(!pressed || !editor.draft) return;
                    var out=editor.draft.slice(),i=editor.selectedIndex;
                    var x=i===0?out[i][0]:i===out.length-1?out[i][0]:Math.max(out[i-1][0]+.001,Math.min(out[i+1][0]-.001,mouse.x/width));
                    out[i]=[x,Math.max(0,Math.min(1,1-mouse.y/height))];editor.draft=out;plot.requestPaint();
                }
                onReleased: {var out=editor.draft;editor.draft=null;if(out) editor.committed(out);editor.ended();plot.requestPaint();}
                onCanceled: {editor.draft=null;editor.ended();plot.requestPaint();}
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ComboBox { objectName:"gradeCurvePointIndex"; Layout.preferredWidth:62; model:editor.points.map(function(p,i){return i+1;});currentIndex:editor.selectedIndex;onActivated:function(i){editor.selectedIndex=i;plot.requestPaint();} }
        TextField { objectName:"gradeCurveX";Layout.fillWidth:true;readOnly:editor.selectedIndex===0 || editor.selectedIndex===editor.points.length-1;text:editor.points[editor.selectedIndex]?Number(editor.points[editor.selectedIndex][0]).toFixed(3):"";validator:DoubleValidator{bottom:0;top:1;locale:"C"} onEditingFinished:if(acceptableInput) editor.submitPoint(Number(text),editor.points[editor.selectedIndex][1]);placeholderText:"Entrada" }
        TextField { objectName:"gradeCurveY";Layout.fillWidth:true;text:editor.points[editor.selectedIndex]?Number(editor.points[editor.selectedIndex][1]).toFixed(3):"";validator:DoubleValidator{bottom:0;top:1;locale:"C"} onEditingFinished:if(acceptableInput) editor.submitPoint(editor.points[editor.selectedIndex][0],Number(text));placeholderText:"Saída" }
        PvsButton {text:"−";small:true;enabled:editor.selectedIndex>0 && editor.selectedIndex<editor.points.length-1;onClicked:editor.removePoint()}
    }
    Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:"Clique para adicionar; arraste para ajustar. Entrada e saída também podem ser editadas pelo teclado.";color:Theme.muted;font.pixelSize:Theme.fontXs}
}
