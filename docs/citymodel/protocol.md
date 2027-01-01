# Ensayo de rasante y volumen

Base 6f8383d. Se mantienen las 16 asociaciones originales de Zúrich, los 44 controles de Delft y el de Augsburgo. Se reserva otra zona con centro 47.3735, 8.5480 y radio 85 m en la misma tesela. Es una prueba espacial de edificios distintos, con la misma campaña y ciudad. Se incluyen todos los emparejamientos del algoritmo anterior y se cuentan las pérdidas y los EGID repetidos.

Se congela el procedimiento antes de abrir la reserva.

1. Conservar volumen firmado y altura de la envolvente íntegra. Mantener la comparación con GVOL sobre los mismos casos y denominador, incluso si la norma de volumen es desconocida.
2. Probar en modo opcional un corte horizontal de la base artificial a la cota P10 del anillo exterior de 5 m del modelo de terreno de 2019. Exigir cobertura del anillo, mismo datum vertical, superficie cerrada, volumen positivo y cubierta intacta. No hacer correcciones por dirección, ciudad, EGID ni diferencia residual.
3. Repetir el MAE de altura contra el P99 de cubierta menos P10 del suelo LiDAR de 2024, con los filtros de la prueba anterior. Comparar también la integral de alturas sobre celdas comunes de 1 m con retornos de techo y plano de cubierta. Indicar área muestreada. El volumen parcial de columnas no equivale a GVOL.
4. Para ofrecer el corte experimental exigir caída del MAE de altura y del error absoluto medio de volumen parcial frente a la envolvente íntegra tanto en desarrollo como en reserva, sin cambiar el conjunto. Si falla, conservar la ruta anterior y dejar el ensayo fuera del generador. No habilitar por defecto.
